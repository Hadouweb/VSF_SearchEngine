from markdown_it import MarkdownIt

PARSER = MarkdownIt(
    "commonmark",
    {"html": False}
).enable("table")


def markdown_to_html(content):

    return PARSER.render(content or "")
