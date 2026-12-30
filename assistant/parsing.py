import io
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

from langchain_text_splitters import RecursiveCharacterTextSplitter
from lxml import html
from pypdf import PdfReader

from assistant.schemas import Chunk

HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
BLOCKS = (
    *HEADINGS, "address", "article", "blockquote", "dd", "div", "dl", "dt", "figure", "li", "main", "ol", "p",
    "pre", "section", "table", "tbody", "td", "th", "thead", "tr", "ul",
)  # fmt: skip
HAS_BLOCK = f".//*[{' or '.join(f'self::{tag}' for tag in BLOCKS)}]"
DROPPED = (
    "//script | //style | //noscript | //template | //nav | //header | //footer | //aside | //form | //svg"
    " | //*[contains(@class, 'breadcrumb') or contains(@class, 'cookie') or contains(@id, 'cookie')]"
)


@dataclass(frozen=True)
class Section:
    heading: str
    page: int | None
    text: str


def parse(data: bytes, content_type: str, title: str) -> list[Section]:
    if content_type == "application/pdf" or data.startswith(b"%PDF"):
        sections = parse_pdf(data, title)
    else:
        sections = parse_html(data, title)
    if sum(len(s.text) for s in sections) < 300:
        raise ValueError(f"Almost no text extracted from '{title}'")
    return sections


def parse_html(data: bytes, title: str) -> list[Section]:
    root = html.fromstring(data, parser=html.HTMLParser(encoding=_encoding(data)))
    for node in root.xpath(DROPPED):
        node.drop_tree()

    sections: list[Section] = []
    path: dict[int, str] = {}
    lines: list[str] = []

    def close() -> None:
        text = clean("\n".join(lines))
        lines.clear()
        if text:
            heading = " > ".join(dict.fromkeys([title, *(path[level] for level in sorted(path))]))
            sections.append(Section(heading, None, text))

    def walk(node: html.HtmlElement) -> None:
        if not isinstance(node.tag, str):
            return
        if node.tag in HEADINGS and not node.xpath("ancestor::table"):
            text = inline(node)
            if text:
                close()
                level = int(node.tag[1])
                for deeper in [key for key in path if key >= level]:
                    del path[deeper]
                path[level] = text
        elif node.tag == "tr":
            cells = [inline(cell) for cell in node.xpath("./td|./th")]
            lines.append(": ".join(cell for cell in cells if cell))
        elif not node.xpath(HAS_BLOCK):
            text = inline(node)
            if text:
                lines.append(f"- {text}" if node.tag == "li" else text)
        else:
            _walk_mixed(node, walk, lines)

    walk(main_content(root))
    close()
    return sections


def _encoding(data: bytes) -> str | None:
    """UTF-8 when the bytes are valid UTF-8, otherwise whatever the page declares."""
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return "utf-8"


def _walk_mixed(node: html.HtmlElement, walk: Callable[[html.HtmlElement], None], lines: list[str]) -> None:
    """A block that holds both loose text and other blocks: keep the text in reading order."""
    loose = [node.text or ""]

    def flush() -> None:
        text = " ".join("".join(loose).split())
        loose.clear()
        if text:
            lines.append(f"- {text}" if node.tag == "li" else text)

    for child in node:
        is_block = isinstance(child.tag, str) and (child.tag in BLOCKS or bool(child.xpath(HAS_BLOCK)))
        if is_block:
            flush()
            walk(child)
        elif child.tag == "br":
            flush()
        elif isinstance(child.tag, str):
            loose.append(inline(child))
        loose.append(child.tail or "")
    flush()


def inline(node: html.HtmlElement) -> str:
    return " ".join(_text(node).split())


def _text(node: html.HtmlElement) -> str:
    parts = [node.text or ""]
    for child in node:
        if isinstance(child.tag, str):
            gap = " " if child.tag in BLOCKS or child.tag == "br" else ""
            parts += [gap, _text(child), gap]
        parts.append(child.tail or "")
    return "".join(parts)


def main_content(root: html.HtmlElement) -> html.HtmlElement:
    """The article when it holds most of the page's main text, otherwise the whole main area."""
    areas = root.xpath("//main | //*[@role='main']") or root.xpath("//body") or [root]
    main = max(areas, key=_length)
    article = max(main.xpath(".//article"), key=_length, default=None)
    return article if article is not None and _length(article) >= _length(main) / 2 else main


def _length(node: html.HtmlElement) -> int:
    return len(" ".join(node.text_content().split()))


def parse_pdf(data: bytes, title: str) -> list[Section]:
    pages = [page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages]
    repeated = _repeated_lines(pages)
    sections = []
    for number, page in enumerate(pages, start=1):
        lines = [line for line in page.splitlines() if _line_key(line) not in repeated]
        text = clean("\n".join(lines))
        if text:
            sections.append(Section(title, number, text))
    return sections


def _line_key(line: str) -> str:
    return re.sub(r"\d+", "#", " ".join(line.split())).strip()


def _repeated_lines(pages: list[str]) -> set[str]:
    """Running headers and footers: lines that open or close at least half of the pages."""
    if len(pages) < 4:
        return set()
    counts: Counter[str] = Counter()
    for page in pages:
        lines = [key for line in page.splitlines() if (key := _line_key(line))]
        counts.update(set(lines[:3] + lines[-3:]))
    return {key for key, count in counts.items() if count >= len(pages) / 2}


def clean(text: str) -> str:
    text = text.replace("\x00", "").replace("\u00ad", "").replace("\u00a0", " ")
    text = re.sub(r"(\w)-\n(?=[a-zà-ù])", r"\1", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def split(sections: list[Section], size: int, overlap: int) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=size, chunk_overlap=overlap, separators=["\n\n", "\n", ". ", "; ", " ", ""]
    )
    chunks: list[Chunk] = []
    for section in sections:
        for text in splitter.split_text(section.text):
            chunks.append(Chunk(position=len(chunks), heading=section.heading, page=section.page, content=text))
    return chunks
