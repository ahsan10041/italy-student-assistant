import io
import re
from collections import Counter
from dataclasses import dataclass

import trafilatura
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from pypdf import PdfReader

from assistant.schemas import Chunk

HEADERS = [("#", "h1"), ("##", "h2"), ("###", "h3"), ("####", "h4")]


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
    markdown = trafilatura.extract(
        data, output_format="markdown", include_tables=True, include_comments=False, favor_recall=True
    )
    if not markdown:
        raise ValueError(f"No main content found in '{title}'")
    sections = []
    for part in MarkdownHeaderTextSplitter(HEADERS).split_text(markdown):
        path = [part.metadata[name].strip("* ") for _, name in HEADERS if part.metadata.get(name)]
        heading = " > ".join([title, *(p for p in path if p != title)])
        sections.append(Section(heading, None, clean(part.page_content.replace("*", ""))))
    return [s for s in sections if s.text]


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
