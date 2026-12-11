"""Shared pieces for company job-board feeds (Greenhouse, Lever).

Why company boards: they are the employers' own public job pages. Greenhouse and Lever serve
them as JSON with no key, for exactly this purpose (Lever: the API is "designed to help you
create a job site"). We read each configured company's board, keep only jobs located in India,
and link every listing back to its original posting.

What we never invent: salary (only Lever's structured salaryRange, when the employer filled it
in), experience (only an explicit "N+ years of experience" phrase in the text), and dates.
"""

import html
import re
from dataclasses import dataclass, field

USER_AGENT = "TalentIntelligenceEngine/1.0 (portfolio project; reads public job boards once a day)"

_INDIA = re.compile(
    r"\b(india|bengaluru|bangalore|hyderabad|pune|mumbai|delhi|new delhi|gurgaon|gurugram|noida|"
    r"chennai|kolkata|ahmedabad|jaipur|kochi|coimbatore|indore|chandigarh|mohali|thiruvananthapuram)\b",
    re.IGNORECASE,
)
_TAG = re.compile(r"<[^>]+>")
_BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h[1-6]|tr)\b[^>]*>", re.IGNORECASE)
# "5+ years of experience", "3-5 years of relevant experience", "8+ years of strong hands-on
# experience": up to three words may sit between "years of" and "experience".
_EXPERIENCE = re.compile(
    r"\b(\d{1,2})\s*(?:\+|(?:-|\u2013|to)\s*(\d{1,2}))?\s*\+?\s*years?'?\s+(?:of\s+)?"
    r"(?:[\w&/-]+\s+){0,3}?experience",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Board:
    ats: str  # "greenhouse" | "lever"
    token: str  # board token / site name in the ATS
    company: str  # display name

    @property
    def source(self) -> str:
        return f"{self.ats}:{self.token}"


@dataclass
class BoardFetch:
    board: Board
    records: list[dict[str, object]] = field(default_factory=list)
    total_on_board: int = 0
    outside_india: int = 0
    unusable: int = 0
    error: str | None = None


class BoardError(Exception):
    """The board can't be read right now (missing, renamed, rate-limited or down)."""


def is_india(*locations: str | None) -> bool:
    return any(loc and _INDIA.search(loc) for loc in locations)


def html_to_text(raw: str | None, *, escaped: bool = False) -> str:
    """Board HTML -> plain text with paragraph breaks kept (skill extraction reads it)."""
    text = html.unescape(raw or "") if escaped else (raw or "")
    text = _BLOCK.sub("\n", text)
    text = html.unescape(_TAG.sub(" ", text))
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def experience_text(description: str) -> str | None:
    """The first explicit experience requirement in the text, verbatim, or None.

    Only phrases tied to the word "experience" count, so "5 years old company" isn't read as a
    requirement. The ingestion pipeline parses the phrase into min/max years."""
    m = _EXPERIENCE.search(description)
    return m.group(0) if m else None
