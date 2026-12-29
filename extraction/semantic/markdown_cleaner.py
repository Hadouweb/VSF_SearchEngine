from markdown_it import MarkdownIt

from bs4 import BeautifulSoup


PARSER = MarkdownIt(
    "commonmark",
    {"html": False}
).enable("table")


def markdown_to_html(content):

    return PARSER.render(content or "")


def visible_text(content):

    soup = BeautifulSoup(
        markdown_to_html(content),
        "lxml"
    )

    return soup.get_text(" ", strip=True)


def extract_markdown_links(content):

    soup = BeautifulSoup(
        markdown_to_html(content),
        "lxml"
    )

    links = []

    for tag in soup.find_all("a", href=True):

        links.append({
            "text": tag.get_text(" ", strip=True),
            "url": tag["href"]
        })

    return links
