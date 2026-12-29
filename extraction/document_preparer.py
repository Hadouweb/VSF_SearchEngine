import io
import html
import re
import mammoth
import pymupdf

from bs4 import BeautifulSoup



def prepare_html(content):

    soup = BeautifulSoup(content, "lxml")

    for tag in soup.find_all([
        "script", "style", "noscript", "template"
    ]):
        tag.decompose()

    for tag in soup.find_all(True):

        if tag.name == "img":
            alt = tag.get("alt", "").strip()
            title = tag.get("title", "").strip()

            if alt or title:
                tag.replace_with(
                    soup.new_string(" ".join(
                        dict.fromkeys(
                            x for x in [alt, title] if x
                        )
                    ))
                )
            else:
                tag.decompose()

            continue

        allowed = {
            "href", "title", "alt", "rowspan",
            "colspan", "scope", "lang", "aria-label",
            "datetime"
        }

        tag.attrs = {
            k: v for k, v in tag.attrs.items()
            if k in allowed
        }

    return str(soup.body or soup)


def prepare_pdf(content):

    sections = []

    with pymupdf.open(
        stream=content,
        filetype="pdf"
    ) as document:

        for page_number, page in enumerate(document, 1):

            blocks = page.get_text("blocks", sort=True)

            parts = [
                f'<section data-page="{page_number}">',
                f'<h2>Page {page_number}</h2>'
            ]

            for block in blocks:

                if len(block) > 6 and block[6] != 0:
                    continue

                text = block[4].strip()

                if not text:
                    continue

                text = html.escape(text)
                text = text.replace("\n", "<br>")

                parts.append(f"<p>{text}</p>")

            parts.append("</section>")
            sections.append("\n".join(parts))

    return "\n".join(sections)


def prepare_docx(content):

    result = mammoth.convert_to_html(
        io.BytesIO(content)
    )

    return prepare_html(result.value)


def prepare_text(content):

    if isinstance(content, bytes):
        content = content.decode(
            "utf-8", errors="replace"
        )

    paragraphs = re.split(
        r"\n\s*\n", content
    )

    return "\n".join(
        "<p>" +
        html.escape(p.strip()).replace("\n", "<br>") +
        "</p>"
        for p in paragraphs
        if p.strip()
    )


def prepare_document(
    content,
    document_type,
    fallback_text=None
):

    kind = str(document_type or "").lower()

    if "pdf" in kind or content.startswith(b"%PDF"):
        return prepare_pdf(content)

    if "docx" in kind or "wordprocessingml" in kind:
        return prepare_docx(content)

    if "html" in kind:
        return prepare_html(content)

    if kind in ("txt", "text", "text/plain"):
        return prepare_text(content)

    if fallback_text:
        return prepare_text(fallback_text)

    raise ValueError(
        f"Unsupported document format: {kind}"
    )

