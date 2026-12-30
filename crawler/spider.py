import gzip
import hashlib
import io
import json
import time

from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import scrapy
import yaml

from defusedxml import ElementTree
import asyncio

from crawler.discovery import (
    hostname,
    normalize_url,
    is_crawl_trap,
    priority_score
)

from crawler.scheduler import (
    register_url,
    get_url_state,
    mark_checked,
    register_external_domains
)

from extraction.pipeline import process_document

from storage.document_repository import (
    save_document,
    get_document
)

from search.indexer import index_batch


ROOT = Path(__file__).resolve().parents[1]

CONFIG = yaml.safe_load(
    (ROOT / "config/settings.yaml").read_text(
        encoding="utf-8-sig"
    )
)


class KnowledgeSpider(scrapy.Spider):

    name = "knowledge"

    def __init__(
        self,
        domains,
        max_pages=100,
        incremental=True,
        *args,
        **kwargs
    ):

        super().__init__(*args, **kwargs)

        self.domains = domains
        self.max_pages = int(max_pages)
        self.incremental = incremental

        self.max_sitemaps = CONFIG["benchmark"][
            "max_sitemaps_per_domain"
        ]

        self.states = {}

        self.metrics = {
            "pages_attempted": 0,
            "pages_received": 0,
            "documents_processed": 0,
            "documents_indexed": 0,
            "unchanged_documents": 0,
            "downloaded_bytes": 0,
            "errors": 0,
            "index_errors": 0,
            "blocked_domains": [],
            "external_domains": set()
        }

        self.extraction_semaphore = asyncio.Semaphore(
            int(kwargs.get("workers", 2))
        )

        self.started = time.monotonic()

    async def start(self):

        for domain in self.domains:

            base = "https://" + domain

            self.states[domain] = {
                "base": base,
                "pending": set(),
                "visited": set(),
                "sitemaps": {base + "/sitemap.xml"},
                "visited_sitemaps": set(),
                "attempted": 0,
                "blocked": False,
                "robots": None
            }

            yield scrapy.Request(
                base + "/robots.txt",
                callback=self.parse_robots,
                errback=self.handle_error,
                meta={
                    "domain": domain,
                    "kind": "robots",
                    "dont_obey_robotstxt": True
                },
                priority=1000,
                dont_filter=True
            )

    def stop_domain(self, domain, reason):

        state = self.states[domain]

        state["blocked"] = True

        if domain not in self.metrics["blocked_domains"]:
            self.metrics["blocked_domains"].append(domain)

        self.logger.warning(
            "DOMAIN STOPPED %s: %s", domain, reason
        )

    def parse_robots(self, response):

        domain = response.meta["domain"]
        state = self.states[domain]

        if response.status not in (200, 404):

            self.stop_domain(
                domain, f"robots HTTP {response.status}"
            )

            return

        parser = RobotFileParser()

        if response.status == 200:

            lines = response.text.splitlines()

            parser.parse(lines)

            for line in lines:

                if line.lower().startswith("sitemap:"):

                    url = normalize_url(
                        line.split(":", 1)[1].strip()
                    )

                    if url and hostname(url) == domain:
                        state["sitemaps"].add(url)

        else:

            parser.parse([])

        state["robots"] = parser

        delay = max(
            CONFIG["crawler"]["download_delay"],
            parser.crawl_delay(
                CONFIG["crawler"]["user_agent"]
            ) or parser.crawl_delay("*") or 0
        )

        slot = self.crawler.engine.downloader.slots.get(domain)

        if slot is not None:
            slot.delay = max(slot.delay, delay)

        state["pending"].add(state["base"] + "/")

        request = self.next_request(domain)

        if request:
            yield request

    def next_request(self, domain):

        state = self.states[domain]

        if state["blocked"]:
            return None

        parser = state["robots"]

        agent = CONFIG["crawler"]["user_agent"]

        while (
            state["sitemaps"]
            and len(state["visited_sitemaps"]) < self.max_sitemaps
        ):

            url = min(state["sitemaps"])

            state["sitemaps"].remove(url)

            if url in state["visited_sitemaps"]:
                continue

            state["visited_sitemaps"].add(url)

            if parser and not parser.can_fetch(agent, url):
                continue

            return scrapy.Request(
                url,
                callback=self.parse_sitemap,
                errback=self.handle_error,
                meta={
                    "domain": domain,
                    "kind": "sitemap"
                },
                priority=500,
                dont_filter=True
            )

        while (
            state["pending"]
            and state["attempted"] < self.max_pages
        ):

            url = max(
                state["pending"],
                key=lambda u: (
                    u == state["base"] + "/",
                    priority_score(u),
                    -len(u),
                    u
                )
            )

            state["pending"].remove(url)

            if url in state["visited"]:
                continue

            state["visited"].add(url)

            if parser and not parser.can_fetch(agent, url):
                continue

            if is_crawl_trap(url):
                continue

            register_url(
                url,
                domain,
                priority=priority_score(url)
            )

            state["attempted"] += 1
            self.metrics["pages_attempted"] += 1

            headers = {}

            if self.incremental:

                previous = get_url_state(url)

                if previous and previous.get("document_id"):

                    if previous.get("etag"):

                        headers["If-None-Match"] = (
                            previous["etag"]
                        )

                    if previous.get("last_modified"):

                        headers["If-Modified-Since"] = (
                            previous["last_modified"]
                        )

            return scrapy.Request(
                url,
                headers=headers,
                callback=self.parse_document,
                errback=self.handle_error,
                meta={
                    "domain": domain,
                    "kind": "document"
                },
                priority=priority_score(url),
                dont_filter=True
            )

        return None

    def request_list(self, domain):

        request = self.next_request(domain)

        return [request] if request else []


    def parse_sitemap(self, response):

        domain = response.meta["domain"]
        state = self.states[domain]

        if response.status in (401, 403, 429):

            self.stop_domain(
                domain, f"sitemap HTTP {response.status}"
            )

            return

        if response.status == 200:

            try:

                body = response.body

                if body.startswith(b"\x1f\x8b"):

                    with gzip.GzipFile(
                        fileobj=io.BytesIO(body)
                    ) as stream:

                        body = stream.read(
                            15 * 1024**2 + 1
                        )

                if len(body) > 15 * 1024**2:
                    raise ValueError("Sitemap too large")

                tree = ElementTree.fromstring(body)

                root_type = tree.tag.split("}")[-1]

                for child in tree:

                    for node in child:

                        if node.tag.split("}")[-1] != "loc":
                            continue

                        url = normalize_url(
                            (node.text or "").strip()
                        )

                        if not url or hostname(url) != domain:
                            continue

                        if root_type == "sitemapindex":

                            if url not in state["visited_sitemaps"]:
                                state["sitemaps"].add(url)

                        elif root_type == "urlset":

                            if not is_crawl_trap(url):
                                state["pending"].add(url)

            except Exception as exc:

                self.logger.debug(
                    "Sitemap error: %s", exc
                )

        request = self.next_request(domain)

        if request:
            yield request

    def add_links(self, domain, links):

        state = self.states[domain]

        external = set()

        for link in links:

            url = normalize_url(
                link.get("target_url", "")
            )

            if not url:
                continue

            target = hostname(url)

            if target == domain:

                if (
                    url not in state["visited"]
                    and not is_crawl_trap(url)
                ):
                    state["pending"].add(url)

            elif target:

                external.add(target)

        self.metrics["external_domains"].update(external)

        if external:
            register_external_domains(external)

    async def parse_document(self, response):

        domain = response.meta["domain"]

        if response.status in (401, 403, 429):

            mark_checked(
                response.url,
                "blocked",
                response.status
            )

            self.stop_domain(
                domain, f"HTTP {response.status}"
            )

            return

        if response.status == 304:

            self.metrics["unchanged_documents"] += 1

            previous = get_url_state(response.url)

            if previous and previous.get("document_id"):

                doc = get_document(previous["document_id"])

                if doc:
                    self.add_links(
                        domain, doc.get("links", [])
                    )

            mark_checked(
                response.url, "processed", 304
            )

            request = self.next_request(domain)

            if request:
                return [request]

            return None

        if response.status != 200:

            self.metrics["errors"] += 1

            mark_checked(
                response.url,
                "error",
                response.status
            )

            return self.request_list(domain)

        self.metrics["pages_received"] += 1

        self.metrics["downloaded_bytes"] += len(
            response.body
        )

        content_type = response.headers.get(
            b"Content-Type", b""
        ).decode("latin-1")

        mime = content_type.split(";")[0].strip().lower()

        supported = (
            mime.startswith("text/")
            or mime in (
                "application/pdf",
                "application/json",
                "application/xml",
                "application/xhtml+xml"
            )
            or mime.endswith("+json")
            or mime.endswith("+xml")
        )

        if not supported:

            mark_checked(
                response.url, "unsupported", 200
            )

            return self.request_list(domain)

        previous = get_url_state(response.url)

        raw_hash = hashlib.sha256(
            response.body
        ).hexdigest()

        if (
            self.incremental
            and previous
            and previous.get("document_id")
            and previous.get("raw_hash") == raw_hash
        ):

            self.metrics["unchanged_documents"] += 1

            doc = get_document(previous["document_id"])

            if doc:
                self.add_links(
                    domain, doc.get("links", [])
                )

            mark_checked(
                response.url, "processed", 200
            )

            return self.request_list(domain)

        http = {
            "http_status": response.status,
            "content_type": content_type,
            "etag": response.headers.get(
                b"ETag", b""
            ).decode("latin-1") or None,
            "last_modified": response.headers.get(
                b"Last-Modified", b""
            ).decode("latin-1") or None
        }

        try:

            async with self.extraction_semaphore:

                result = await asyncio.to_thread(
                    self.process_and_store,
                    response.url,
                    response.body,
                    content_type,
                    http
                )

        except Exception as exc:

            self.metrics["errors"] += 1

            self.logger.error(
                "Processing failed %s: %s",
                response.url,
                exc
            )

            mark_checked(
                response.url,
                "extraction_error",
                error=str(exc)
            )

            return self.request_list(domain)

        return self.processing_complete(
            result,
            domain,
            response.url
        )

    def process_and_store(
        self, url, content, content_type, http
    ):

        result = process_document(
            url=url,
            content=content,
            content_type=content_type,
            http_metadata=http
        )

        if not result["success"]:
            return result

        doc = result["document"]

        # Le texte complet est transitoire, même dans la file SQLite du collecteur.
        from crawler.observations import place_facts
        doc = {**{k:doc[k] for k in ("title", "url", "domain", "canonical_url", "raw_hash",
               "text_hash", "mime_type", "extracted_at", "language", "categories", "document_type",
               "coordinates", "addresses", "relevance_score") if k in doc},
               "metadata":{"http":{k:v for k,v in http.items() if k in ("etag","last_modified","http_status")}},
               "facts":place_facts(doc.get("full_content") or doc.get("content") or "")}
        links = result["document"].get("links", [])
        doc["id"] = save_document(doc)
        result["document"] = dict(doc, links=links)

        result["indexed"] = False

        try:

            index_batch([doc])

            result["indexed"] = True

        except Exception as exc:

            result["index_error"] = str(exc)

        return result

    def processing_complete(
        self, result, domain, url
    ):

        if result["success"]:

            self.metrics["documents_processed"] += 1

            if result.get("indexed"):
                self.metrics["documents_indexed"] += 1
            else:
                self.metrics["index_errors"] += 1

            doc = result["document"]

            self.add_links(
                domain, doc.get("links", [])
            )

            self.logger.info(
                "DOCUMENT %s | score=%s | %.0f ms | %s",
                doc["id"],
                doc["relevance_score"],
                result["duration_ms"],
                doc.get("title") or url
            )

        else:

            self.metrics["errors"] += 1

            mark_checked(
                url,
                "extraction_error",
                200,
                result.get("error")
            )

        return self.request_list(domain)

    def processing_failed(
        self, failure, domain, url
    ):

        self.metrics["errors"] += 1

        self.logger.error(
            "Processing failed %s: %s", url, failure
        )

        mark_checked(
            url,
            "extraction_error",
            error=str(failure.value)
        )

        return self.request_list(domain)

    def handle_error(self, failure):

        domain = failure.request.meta["domain"]

        self.metrics["errors"] += 1

        if failure.request.meta["kind"] == "robots":

            self.stop_domain(domain, str(failure.value))

            return None

        return self.request_list(domain)

    def closed(self, reason):

        elapsed = time.monotonic() - self.started

        report = dict(self.metrics)

        report["external_domains"] = sorted(
            report["external_domains"]
        )

        report["spider_exceptions"] = self.crawler.stats.get_value(
            "spider_exceptions/count", 0
        )

        report["duration_seconds"] = round(elapsed, 2)

        report["finish_reason"] = reason

        report["documents_per_minute"] = round(
            report["documents_processed"]
            / max(elapsed, 1) * 60,
            2
        )

        report["downloaded_mib"] = round(
            report["downloaded_bytes"] / 1024**2,
            2
        )

        report["domains"] = {
            domain: {
                "attempted": state["attempted"],
                "pending": len(state["pending"]),
                "visited": len(state["visited"]),
                "blocked": state["blocked"]
            }
            for domain, state in self.states.items()
        }

        report_path = (
            ROOT / "benchmarks/results/crawler_integrated.json"
        )

        report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

        print("\nCRAWLER SUMMARY")
        print(json.dumps(report, indent=2, ensure_ascii=False))
        print("\nReport:", report_path)