"""Parses the Critic's verdict for the orchestrator's quality gate. Fails closed.

This is the output *contract* the Critic publishes (POSTS REVIEW / VISUALS REVIEW /
OVERALL ASSESSMENT), not Critic logic: the orchestrator runs as a separate service
and cannot import the Critic's code. Anything that does not match the contract
exactly, or is internally inconsistent, returns None, and None never approves.

Rules checked (the same ones the Critic's own guard enforces):
- the three sections, in order, with every field present
- scores are X/10 with X in 1-10 (VISUALS may be N/A only when NOT_REVIEWED)
- a status follows its score: 7 or more is APPROVED, otherwise NEEDS_REVISION
- All Approved is YES exactly when POSTS is APPROVED and VISUALS is APPROVED or
  NOT_REVIEWED
"""

import re
from dataclasses import dataclass
from typing import Optional

APPROVAL_THRESHOLD = 7
REVIEW_ERROR_TAG = "[REVIEW_ERROR]"
SECTIONS = ("POSTS REVIEW", "VISUALS REVIEW", "OVERALL ASSESSMENT")
REVIEW_FIELDS = ("Score", "Status", "What Works", "Issues", "Suggestions")
OVERALL_FIELDS = ("All Approved", "Priority Revisions", "Overall Score")

_HEADER_RE = re.compile(r"^\s*\*\*(POSTS REVIEW|VISUALS REVIEW|OVERALL ASSESSMENT):\*\*\s*$", re.MULTILINE)
_FIELD_RE = re.compile(r"^\s*-\s*(?:\*\*)?([A-Za-z ]+?)(?:\*\*)?\s*:\s*(?:\*\*)?\s*(.*?)\s*$")
_SCORE_RE = re.compile(r"^(\d{1,2})\s*/\s*10$")


@dataclass(frozen=True)
class Verdict:
    posts_score: int
    posts_status: str
    posts_issues: str
    posts_suggestions: str
    visuals_score: Optional[int]
    visuals_status: str
    visuals_issues: str
    visuals_suggestions: str
    all_approved: bool
    priority: str
    overall_score: int
    review_error: bool

    @property
    def approved(self) -> bool:
        """Approved only if the verdict says so and no review failed."""
        return self.all_approved and not self.review_error

    def as_dict(self) -> dict:
        return {k: getattr(self, k) for k in self.__dataclass_fields__} | {"approved": self.approved}


def _score(value: str) -> Optional[int]:
    m = _SCORE_RE.match(value.strip())
    return int(m.group(1)) if m and 1 <= int(m.group(1)) <= 10 else None


def _status_for(score: int) -> str:
    return "APPROVED" if score >= APPROVAL_THRESHOLD else "NEEDS_REVISION"


def parse(text: str) -> Optional[Verdict]:
    """Returns the Verdict, or None if the text breaks the contract in any way."""
    if not isinstance(text, str):
        return None
    headers = list(_HEADER_RE.finditer(text))
    if [h.group(1) for h in headers] != list(SECTIONS):
        return None
    lines = text.splitlines()
    starts = [text[:h.start()].count("\n") for h in headers] + [len(lines)]
    sections = {}
    for i, name in enumerate(SECTIONS):
        wanted = OVERALL_FIELDS if name == "OVERALL ASSESSMENT" else REVIEW_FIELDS
        values = {}
        for n in range(starts[i] + 1, starts[i + 1]):
            m = _FIELD_RE.match(lines[n])
            if m and m.group(1).strip() in wanted:
                values.setdefault(m.group(1).strip(), m.group(2).strip())
        if any(f not in values for f in wanted):
            return None
        sections[name] = values
    posts, visuals, overall = (sections[s] for s in SECTIONS)

    posts_score = _score(posts["Score"])
    if posts_score is None or posts["Status"] != _status_for(posts_score):
        return None

    if visuals["Status"] == "NOT_REVIEWED":
        if visuals["Score"] != "N/A":
            return None
        visuals_score = None
    else:
        visuals_score = _score(visuals["Score"])
        if visuals_score is None or visuals["Status"] != _status_for(visuals_score):
            return None

    if overall["All Approved"] not in ("YES", "NO"):
        return None
    all_approved = overall["All Approved"] == "YES"
    expected = posts["Status"] == "APPROVED" and visuals["Status"] in ("APPROVED", "NOT_REVIEWED")
    if all_approved != expected:
        return None
    overall_score = _score(overall["Overall Score"])
    if overall_score is None:
        return None

    return Verdict(
        posts_score=posts_score, posts_status=posts["Status"],
        posts_issues=posts["Issues"], posts_suggestions=posts["Suggestions"],
        visuals_score=visuals_score, visuals_status=visuals["Status"],
        visuals_issues=visuals["Issues"], visuals_suggestions=visuals["Suggestions"],
        all_approved=all_approved, priority=overall["Priority Revisions"],
        overall_score=overall_score, review_error=REVIEW_ERROR_TAG in text,
    )
