import re

from bs4 import BeautifulSoup, Tag, NavigableString, Comment


GROUP_TAGS = {
    "nav", "footer", "form",
    "table", "ul", "ol", "dl"
}

ATOMIC_TAGS = {
    "h1", "h2", "h3", "h4", "h5", "h6",
    "p", "blockquote", "pre", "figcaption",
    "address", "li", "dt", "dd"
}

CONTAINER_TAGS = {
    "div", "section", "article", "main",
    "header", "aside", "body"
}

HEADINGS = {
    "h1", "h2", "h3", "h4", "h5", "h6"
}

BLOCK_TAGS = GROUP_TAGS | ATOMIC_TAGS | CONTAINER_TAGS


def clean_text(text):

    return re.sub(r"\s+", " ", text).strip()


def compact_representation(tag):

    if tag.name == "table":

        rows = []

        for row in tag.find_all("tr"):

            cells = [
                clean_text(cell.get_text(" ", strip=True))
                for cell in row.find_all(
                    ["th", "td"],
                    recursive=False
                )
            ]

            if cells:
                rows.append(" | ".join(cells))

        if rows:
            return "\n".join(rows)

    if tag.name in ("ul", "ol"):

        items = [
            "- " + clean_text(
                item.get_text(" ", strip=True)
            )
            for item in tag.find_all(
                "li", recursive=False
            )
        ]

        if items:
            return "\n".join(items)

    return clean_text(tag.get_text(" ", strip=True))


def number_blocks(content):

    soup = BeautifulSoup(content, "lxml")

    root = soup.body or soup

    for tag in root.find_all(True):
        tag.attrs.pop("data-qwen-id", None)

    blocks = {}

    heading_context = {}

    def register(tag):

        text = compact_representation(tag)

        if not text:
            return

        block_id = len(blocks) + 1

        tag["data-qwen-id"] = str(block_id)

        if tag.name in HEADINGS:

            level = int(tag.name[1])

            for key in list(heading_context):

                if key >= level:
                    del heading_context[key]

            heading_context[level] = text

        context = " > ".join(
            heading_context[k]
            for k in sorted(heading_context)
        )

        blocks[block_id] = {
            "id": block_id,
            "tag": tag.name,
            "text": text,
            "context": context,
            "protected": tag.name in HEADINGS
        }

    def walk(parent):

        for child in list(parent.children):

            if isinstance(child, Comment):
                continue

            if isinstance(child, NavigableString):

                if not str(child).strip():
                    continue

                wrapper = soup.new_tag("span")

                child.wrap(wrapper)

                register(wrapper)

                continue

            if not isinstance(child, Tag):
                continue

            if child.name in {
                "script", "style", "template"
            }:
                continue

            if not child.get_text(strip=True):
                continue

            # Group complete lists, tables and navigation.
            if child.name in GROUP_TAGS:

                register(child)

                continue

            # Paragraphs and headings are atomic.
            if child.name in ATOMIC_TAGS:

                register(child)

                continue

            # A container without structural children
            # can be treated as one independent block.
            descendants = child.find(
                list(BLOCK_TAGS)
            )

            if descendants is None:

                register(child)

                continue

            # Never number both parent and child.
            walk(child)

    walk(root)

    return str(root), blocks


def remove_blocks(numbered_html, block_ids):

    soup = BeautifulSoup(numbered_html, "lxml")

    selected = set(block_ids)

    tags = soup.find_all(
        attrs={"data-qwen-id": True}
    )

    for tag in reversed(tags):

        if tag.attrs is None:
            continue

        block_id = int(tag["data-qwen-id"])

        if block_id in selected:
            tag.decompose()

    for tag in soup.find_all(True):

        tag.attrs.pop("data-qwen-id", None)

    return str(soup.body or soup)
