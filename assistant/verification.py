import re
import unicodedata

from assistant.schemas import Citation, CitedStatement, DraftAnswer, Passage

MIN_QUOTE_LENGTH = 8

NUMBER_WORDS = {
    "1": "un uno una one", "2": "due two", "3": "tre three", "4": "quattro four", "5": "cinque five",
    "6": "sei six", "7": "sette seven", "8": "otto eight", "9": "nove nine", "10": "dieci ten",
    "12": "dodici twelve", "15": "quindici fifteen", "20": "venti twenty", "30": "trenta thirty",
    "60": "sessanta sixty", "90": "novanta ninety",
}  # fmt: skip


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[*_#|`]", " ", text)
    text = re.sub(r"[‘’´]", "'", text)
    text = re.sub(r"[“”«»]", '"', text)
    text = re.sub(r"[‐-―]", "-", text)
    return " ".join(text.split())


def numbers(text: str) -> set[str]:
    """Numbers in a canonical form, so 1.040, 1,040 and 1040 are the same and so are 16,00 and 16."""
    found = set()
    for token in re.findall(r"\d+(?:[.,]\d+)*", text):
        parts = re.split(r"[.,]", token)
        decimals = ""
        if len(parts) > 1 and len(parts[-1]) != 3:
            decimals = parts.pop().rstrip("0")
        whole = "".join(parts).lstrip("0") or "0"
        found.add(f"{whole}.{decimals}" if decimals else whole)
    return found


def numbers_supported(statement: str, evidence: str) -> bool:
    available = numbers(evidence)
    words = set(re.findall(r"\w+", normalize(evidence)))
    return all(n in available or words & set(NUMBER_WORDS.get(n, "").split()) for n in numbers(statement))


def checked_definition(text: str) -> str | None:
    """A definition has no source, so it may not contain figures that a student could rely on."""
    text = text.strip()
    return text if text and not numbers(text) else None


def verify(
    draft: DraftAnswer, passages: list[Passage], question: str
) -> tuple[list[CitedStatement], list[Citation]]:
    """Keep only statements with a real quote and no number that is missing from the cited passages."""
    contents = [normalize(p.content) for p in passages]
    cited: dict[int, list[str]] = {}
    kept: list[tuple[str, list[int]]] = []

    for statement in draft.statements:
        quotes: dict[int, list[str]] = {}
        for quote in statement.quotes:
            index = quote.passage - 1
            text = normalize(quote.text).strip(" .\"'")
            if 0 <= index < len(passages) and len(text) >= MIN_QUOTE_LENGTH and text in contents[index]:
                quotes.setdefault(index, []).append(quote.text.strip())
        evidence = "\n".join([question, *(passages[i].content for i in quotes)])
        if not quotes or not numbers_supported(statement.text, evidence):
            continue
        kept.append((statement.text.strip(), list(quotes)))
        for index, texts in quotes.items():
            cited.setdefault(index, []).extend(t for t in texts if t not in cited.get(index, []))

    order = {index: number for number, index in enumerate(cited, start=1)}
    statements = [CitedStatement(text=text, citations=[order[i] for i in used]) for text, used in kept]
    citations = [
        Citation(
            number=order[index],
            **passages[index].model_dump(
                include={"document_id", "title", "publisher", "url", "page", "heading", "fetched_at"}
            ),
            quotes=texts,
        )
        for index, texts in cited.items()
    ]
    return statements, citations
