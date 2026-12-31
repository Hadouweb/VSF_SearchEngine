import argparse
import json
from pathlib import Path

import yaml
from scrapy.crawler import CrawlerProcess

from crawler.spider import KnowledgeSpider

from storage.database import initialize_database
from search.indexer import initialize_index


ROOT = Path(__file__).resolve().parent

CONFIG = yaml.safe_load(
    (ROOT / "config/settings.yaml").read_text(
        encoding="utf-8-sig"
    )
)


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--domains",
        type=int,
        default=20
    )

    parser.add_argument(
        "--pages",
        type=int,
        default=100
    )

    parser.add_argument(
        "--duration",
        type=int,
        default=1800
    )

    parser.add_argument(
        "--workers",
        type=int,
        default=2
    )

    parser.add_argument(
        "--fresh",
        action="store_true"
    )

    args = parser.parse_args()

    if not 1 <= args.domains <= 100:
        parser.error("--domains must be between 1 and 100")

    if args.pages < 1 or args.duration < 1:
        parser.error("Pages and duration must be positive")

    if not 1 <= args.workers <= 8:
        parser.error("--workers must be between 1 and 8")

    domains = json.loads(
        (ROOT / "config/seed_domains.json").read_text(
            encoding="utf-8-sig"
        )
    )[:args.domains]

    initialize_database()
    initialize_index()

    crawler = CONFIG["crawler"]

    settings = {
        "USER_AGENT": crawler["user_agent"],

        "ROBOTSTXT_OBEY": True,

        "CONCURRENT_REQUESTS": len(domains) + 4,

        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,

        "DOWNLOAD_DELAY": crawler["download_delay"],

        "DOWNLOAD_DELAY_JITTER": 0,

        "DOWNLOAD_TIMEOUT": crawler["download_timeout"],

        "DOWNLOAD_MAXSIZE": crawler["max_document_size_mb"] * 1024**2,

        "DOWNLOAD_WARNSIZE": 10 * 1024**2,

        "AUTOTHROTTLE_ENABLED": True,

        "AUTOTHROTTLE_START_DELAY": crawler["download_delay"],

        "AUTOTHROTTLE_MAX_DELAY": 60.0,

        "AUTOTHROTTLE_TARGET_CONCURRENCY": 1.0,

        "RETRY_ENABLED": False,

        "REDIRECT_ENABLED": False,

        "METAREFRESH_ENABLED": False,

        "COOKIES_ENABLED": False,

        "TELNETCONSOLE_ENABLED": False,

        "HTTPERROR_ALLOW_ALL": True,

        "REACTOR_THREADPOOL_MAXSIZE": 10,

        "CLOSESPIDER_TIMEOUT": args.duration,

        "LOG_LEVEL": "INFO",

        "LOGSTATS_INTERVAL": 15,

        "EXTENSIONS": {
            "scrapy.extensions.remote_control.RemoteControl": None
        }
    }

    print("\nSEARCH ENGINE CRAWLER")
    print("Domains:", len(domains))
    print("Pages per domain:", args.pages)
    print("Extraction thread pool:", args.workers)
    print("Duration limit:", args.duration)
    print("Incremental:", not args.fresh)

    process = CrawlerProcess(settings)

    process.crawl(
        KnowledgeSpider,
        domains=domains,
        max_pages=args.pages,
        workers=args.workers,
        incremental=not args.fresh
    )

    process.start()


if __name__ == "__main__":
    main()