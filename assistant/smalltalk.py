import re

HELP = "Ask me about residence permits, health care, tax codes, student work, scholarships or ISEE in Italy."
NEXT = "Ask me anything else you need to sort out."

GREETING = (
    r"(hi+|hey+|hello+|hallo|ciao|salve|buongiorno|buonasera|good (morning|afternoon|evening)"
    r"|a?s?salam\w*( (o|u))?( \w*laikum)?)( there| everyone)?"
)
HOW_ARE_YOU = rf"({GREETING} )?(how are you|how r u|hows it going|how is it going|whats up|sup)( doing)?( today)?"
THANKS = r"(ok |okay |great |perfect )?(thanks|thank you|thx|grazie)( a lot| so much| very much| mille)?"
OKAY = r"(ok|okay|cool|great|nice|perfect|got it)"
BYE = r"(bye|goodbye|see you|arrivederci)"
ABOUT = (
    r"help|(who|what) are you|what is this|what (can|do) you do|what can i ask( you)?"
    r"|(how )?can you help( me)?"
)

REPLIES = {
    GREETING: f"Hi! {HELP}",
    HOW_ARE_YOU: f"Doing well, thanks! {HELP}",
    THANKS: f"You're welcome! {NEXT}",
    OKAY: f"Great. {NEXT}",
    BYE: "Bye, and good luck with the paperwork!",
    ABOUT: "I answer questions about Italian paperwork for international students, and show you the"
    f" official sentence behind each answer. {HELP}",
}


def small_talk(message: str) -> str | None:
    """A reply to greetings and thanks, which need no search. None for anything else."""
    text = " ".join(re.sub(r"[^\w\s]", "", message.casefold()).split())
    return next((reply for pattern, reply in REPLIES.items() if re.fullmatch(pattern, text)), None)
