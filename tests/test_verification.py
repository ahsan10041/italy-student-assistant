import pytest

from assistant.schemas import DraftAnswer, Quote, Statement
from assistant.verification import numbers, numbers_supported, verify
from tests.conftest import make_passage

PASSAGES = [
    make_passage(1, "Il rinnovo va chiesto almeno **due mesi** prima della scadenza."),
    make_passage(2, "Il limite annuale è di 1.040 ore e di 20 ore settimanali."),
]


def draft(text: str, *quotes: tuple[int, str]) -> DraftAnswer:
    statement = Statement(text=text, quotes=[Quote(passage=p, text=t) for p, t in quotes])
    return DraftAnswer(answerable=True, statements=[statement])


@pytest.mark.parametrize(
    "text, expected",
    [("1.040 ore", {"1040"}), ("1,040 hours", {"1040"}), ("€16,00", {"16"}), ("28.339,88", {"28339.88"}),
     ("28,339.88", {"28339.88"}), ("2,50", {"2.5"})],
)  # fmt: skip
def test_numbers_ignore_formatting(text, expected):
    assert numbers(text) == expected


def test_number_words_count_as_support():
    assert numbers_supported("at least 2 months", "almeno due mesi")
    assert not numbers_supported("at least 3 months", "almeno due mesi")


def test_keeps_statement_with_real_quote():
    statements, citations = verify(
        draft("Apply 2 months before it expires.", (1, "almeno due mesi prima")), PASSAGES, ""
    )
    assert statements[0].citations == [1]
    assert citations[0].quotes == ["almeno due mesi prima"]


def test_drops_invented_quote_wrong_passage_and_wrong_number():
    assert verify(draft("It is free.", (1, "il rinnovo è gratuito")), PASSAGES, "") == ([], [])
    assert verify(draft("Two months.", (2, "almeno due mesi prima")), PASSAGES, "") == ([], [])
    assert verify(draft("Two months.", (9, "almeno due mesi prima")), PASSAGES, "") == ([], [])
    assert verify(draft("The limit is 25 hours.", (2, "20 ore settimanali")), PASSAGES, "") == ([], [])


def test_citations_are_numbered_in_order_of_use():
    answer = DraftAnswer(
        answerable=True,
        statements=[
            Statement(text="20 hours.", quotes=[Quote(passage=2, text="20 ore settimanali")]),
            Statement(text="Two months.", quotes=[Quote(passage=1, text="due mesi prima")]),
        ],
    )
    statements, citations = verify(answer, PASSAGES, "")
    assert [s.citations for s in statements] == [[1], [2]]
    assert citations[0].number == 1 and "20 ore settimanali" in citations[0].quotes
