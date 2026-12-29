import re

from bs4 import BeautifulSoup, Tag, NavigableString, Comment


HEADINGS = {
    "h1", "h2", "h3", "h4", "h5", "h6"
}

ATOMIC = {
    "p", "blockquote", "pre",
    "address", "figcaption",
    "li", "dt", "dd"
}

STRUCTURAL = HEADINGS | ATOMIC | {
    "div", "section", "article",
    "main", "aside", "header", "footer",
    "nav", "form", "ul", "ol",
    "dl", "table", "tr"
}


def clean_text(text):

    return re.sub(r"\s+", " ", text).strip()


def segment_html(content):

    soup = BeautifulSoup(content, "lxml")

    root = soup.body or soup

    passages = []

    headings = {}

    def add_passage(text, kind, fragment=None):

        text = clean_text(text)

        if not text:
            return

        passages.append({
            "position": len(passages) + 1,
            "type": kind,
            "section": " > ".join(
                headings[level]
                for level in sorted(headings)
            ),
            "text": text,
            "html": fragment
        })

    def walk(parent):

        for child in list(parent.children):

            if isinstance(child, Comment):
                continue

            if isinstance(child, NavigableString):

                add_passage(
                    str(child),
                    "text"
                )

                continue

            if not isinstance(child, Tag):
                continue

            if child.name in {
                "script", "style", "template"
            }:
                continue

            if child.name in HEADINGS:

                level = int(child.name[1])

                for key in list(headings):

                    if key >= level:
                        del headings[key]

                headings[level] = clean_text(
                    child.get_text(" ", strip=True)
                )

                add_passage(
                    headings[level],
                    "heading",
                    str(child)
                )

                continue

            if child.name == "table":

                rows = []

                for row in child.find_all("tr"):

                    cells = [
                        clean_text(
                            cell.get_text(" ", strip=True)
                        )
                        for cell in row.find_all(
                            ["td", "th"],
                            recursive=False
                        )
                    ]

                    if cells:
                        rows.append(" | ".join(cells))

                add_passage(
                    " ; ".join(rows) or
                    child.get_text(" ", strip=True),
                    "table",
                    str(child)
                )

                continue

            if child.name in ATOMIC:

                # Avoid flattening nested structural blocks.
                if child.find(
                    list(STRUCTURAL),
                    recursive=True
                ):

                    walk(child)

                else:

                    add_passage(
                        child.get_text(" ", strip=True),
                        child.name,
                        str(child)
                    )

                continue

            if child.find(list(STRUCTURAL)):

                walk(child)

            else:

                add_passage(
                    child.get_text(" ", strip=True),
                    child.name,
                    str(child)
                )

    walk(root)

    return passages


def segment_text(content):

    passages = []

    paragraphs = re.split(
        r"\n\s*\n|\n",
        content or ""
    )

    for paragraph in paragraphs:

        text = clean_text(paragraph)

        if not text:
            continue

        passages.append({
            "position": len(passages) + 1,
            "type": "paragraph",
            "section": "",
            "text": text,
            "html": None
        })

    return passages
