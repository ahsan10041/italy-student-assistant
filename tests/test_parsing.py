import io

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from assistant.parsing import Section, clean, parse, split

HTML = """<html><head><title>x</title></head><body>
<nav><a href="/">Home</a><a href="/news">News</a></nav>
<main><article><h1>Permesso di soggiorno</h1>
<p>Questa pagina spiega come chiedere il permesso di soggiorno per motivi di studio agli studenti stranieri.</p>
<h2>Primo rilascio</h2>
<p>La richiesta va presentata entro <strong>8 giorni</strong> dall'arrivo in Italia presso un ufficio postale abilitato.</p>
<ul><li>Fotocopia del passaporto valido e del visto di ingresso per studio</li>
<li>Marca da bollo da 16,00 euro acquistata in tabaccheria</li></ul>
<h2>Rinnovo</h2>
<p>Il rinnovo va chiesto almeno due mesi prima della scadenza, con il certificato degli esami sostenuti.</p>
</article></main><footer>Copyright</footer></body></html>"""


def make_pdf(pages: list[list[str]]) -> bytes:
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for lines in pages:
        page = writer.add_blank_page(595, 842)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        body = " ".join(f"({line}) Tj T*" for line in lines)
        stream.set_data(f"BT /F1 12 Tf 14 TL 50 780 Td {body} ET".encode())
        page[NameObject("/Contents")] = stream
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_html_keeps_sections_and_drops_navigation():
    sections = parse(HTML.encode(), "text/html", "Permesso di soggiorno")
    text = "\n".join(s.text for s in sections)
    renewal = next(s for s in sections if s.heading.endswith("Rinnovo"))
    assert renewal.heading == "Permesso di soggiorno > Rinnovo"
    assert "due mesi" in renewal.text
    assert "entro 8 giorni" in text and "16,00 euro" in text
    assert "News" not in text


def test_pdf_keeps_page_numbers_and_drops_running_headers():
    topics = ["deadlines", "documents", "amounts", "housing", "appeals"]
    data = make_pdf(
        [[f"Call 2026 page {n}", f"This page explains the {topic}. " * 4] for n, topic in enumerate(topics, 1)]
    )
    sections = parse(data, "application/pdf", "Call")
    assert [s.page for s in sections] == [1, 2, 3, 4, 5]
    assert "explains the amounts" in sections[2].text
    assert "Call 2026" not in sections[2].text


def test_empty_page_is_an_error():
    with pytest.raises(ValueError):
        parse(b"<html><body><p>Access denied</p></body></html>", "text/html", "Page")


def test_clean_joins_hyphenated_words():
    assert clean("per-\nmesso  di\u00a0soggiorno\n\n\n\nfine") == "permesso di soggiorno\n\nfine"


def test_split_keeps_heading_and_page():
    chunks = split([Section("A > B", 4, "Una frase breve. " * 40)], size=200, overlap=30)
    assert len(chunks) > 2
    assert all(len(c.content) <= 200 and c.page == 4 and c.heading == "A > B" for c in chunks)
    assert [c.position for c in chunks] == list(range(len(chunks)))
