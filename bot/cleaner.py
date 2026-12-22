"""Turn Zendesk article HTML into clean, self-contained Markdown."""

from __future__ import annotations

import re
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup, NavigableString, Tag
from markdownify import MarkdownConverter

from .scraper import BASE_URL, Article

# Attributes worth keeping; everything else (style, class, id, data-*) is noise.
KEEP_ATTRS = {"a": {"href", "title"}, "img": {"src", "alt"}}
UNWRAP_TAGS = ["span", "font", "u", "div", "figure", "section", "article", "colgroup"]
DROP_TAGS = ["script", "style", "noscript", "col", "button", "form", "input"]


def slug_for(article: Article) -> str:
    """Filename stem, e.g. '360051014713-how-to-use-youtube-with-optisigns'.

    Zendesk's URL slug already starts with the article id, which keeps names
    unique when two articles share a title.
    """
    tail = urlparse(article.html_url).path.rstrip("/").rsplit("/", 1)[-1]
    slug = re.sub(r"[^a-z0-9]+", "-", tail.lower()).strip("-")
    return slug or str(article.id)


def _absolute(url: str, page_url: str) -> str:
    url = url.strip()
    if url.startswith("#"):
        # In-page anchor: point at the live article so the link still works
        # once the text is outside the page (e.g. quoted by the bot).
        return page_url.split("#")[0] + url
    if url.startswith("//"):
        return "https:" + url
    return urljoin(BASE_URL + "/", url)


def _embed_to_link(soup: BeautifulSoup, tag: Tag, page_url: str) -> None:
    src = tag.get("src") or (tag.find("source") or {}).get("src")
    if not src:
        tag.decompose()
        return
    src = _absolute(src, page_url)
    label = tag.get("title") or ("YouTube video" if "youtube" in src else "Video")
    p = soup.new_tag("p")
    a = soup.new_tag("a", href=src)
    a.string = f"Video: {label}"
    p.append(a)
    tag.replace_with(p)


def _flatten_cell(cell: Tag) -> None:
    """Markdown table cells must be one line: turn blocks into inline text."""
    for br in cell.find_all("br"):
        br.replace_with(" ")
    for li in cell.find_all("li"):
        li.insert(0, NavigableString("• "))
        li.append(NavigableString(" "))
        li.unwrap()
    for block in cell.find_all(["p", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6"]):
        block.append(NavigableString(" "))
        block.unwrap()


def _convert_tables(soup: BeautifulSoup) -> None:
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        max_cols = max((len(r.find_all(["td", "th"])) for r in rows), default=0)
        if max_cols <= 1:
            # One-column tables are used as "NOTE"/"TIP" callouts: render as a
            # blockquote so the text keeps its paragraphs and lists.
            quote = soup.new_tag("blockquote")
            for cell in table.find_all(["td", "th"]):
                for child in list(cell.children):
                    quote.append(child.extract())
            table.replace_with(quote)
        else:
            for cell in table.find_all(["td", "th"]):
                _flatten_cell(cell)
            # Zendesk tables rarely use <th>; without one markdownify emits an
            # empty header row. Treat the first row as the header instead.
            if not table.find("th") and rows:
                for cell in rows[0].find_all("td"):
                    cell.name = "th"


def _preprocess(html: str, page_url: str) -> BeautifulSoup:
    soup = BeautifulSoup(html, "html.parser")

    for name in DROP_TAGS:
        for t in soup.find_all(name):
            t.decompose()
    for t in soup.find_all(["iframe", "video"]):
        _embed_to_link(soup, t, page_url)

    # <a name="X"></a> anchor targets carry no text.
    for a in soup.find_all("a"):
        if not a.get("href") and not a.get_text(strip=True):
            a.decompose()

    # The article title becomes the single H1, so demote any H1 in the body.
    for h in soup.find_all("h1"):
        h.name = "h2"
    # Bold/colour wrappers inside headings produce "## **Title**".
    for h in soup.find_all(["h2", "h3", "h4", "h5", "h6"]):
        for inner in h.find_all(["strong", "b", "em", "span"]):
            inner.unwrap()

    _convert_tables(soup)

    for name in UNWRAP_TAGS:
        for t in soup.find_all(name):
            t.unwrap()

    for t in soup.find_all(True):
        keep = KEEP_ATTRS.get(t.name, set())
        if t.name == "code" and t.parent and t.parent.name == "pre":
            keep = {"class"}  # language hint for fenced blocks
        t.attrs = {k: v for k, v in t.attrs.items() if k in keep}
        if t.name == "a" and t.get("href"):
            t["href"] = _absolute(t["href"], page_url)
        if t.name == "img" and t.get("src"):
            t["src"] = _absolute(t["src"], page_url)

    return soup


def _code_language(el: Tag) -> str:
    code = el.find("code")
    classes = code.get("class", []) if code else []
    for c in classes:
        if c.startswith("language-") and c != "language-auto":
            return c.removeprefix("language-")
    return ""


def _postprocess(md: str) -> str:
    lines = [line.rstrip() for line in md.splitlines()]
    text = "\n".join(lines)
    text = re.sub(r"\*\*\s*\*\*", "", text)        # empty bold left by stripping
    text = re.sub(r"^[ \t]*\\?\*\*[ \t]*$", "", text, flags=re.M)
    text = re.sub(r"^>\s*$\n(?=>\s*$)", "", text, flags=re.M)  # stacked empty quote lines
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def html_to_markdown(html: str, page_url: str = BASE_URL) -> str:
    soup = _preprocess(html, page_url)
    md = MarkdownConverter(
        heading_style="ATX",
        bullets="-",
        escape_underscores=False,
        code_language_callback=_code_language,
        strip=["hr"],
    ).convert_soup(soup)
    return _postprocess(md)


def render_article(article: Article) -> str:
    """Full Markdown document. The URL line sits at the top so it lands in the
    first chunk and the assistant can cite it.

    No timestamp in the text: the content hash must change only when the
    article's words change (updated_at is stored as a file attribute instead).
    """
    body = html_to_markdown(article.body, article.html_url)
    return (
        f"# {article.title}\n\n"
        f"Article URL: {article.html_url}\n\n"
        f"{body}"
    )
