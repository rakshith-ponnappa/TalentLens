"""
redaction.py  -  Strip personal identifiers from a resume before an LLM sees it.

The LLM only needs skills, experience, education and certifications. Contact
details are read locally with the same patterns as heuristic mode and put back
into the parsed profile afterwards, so nothing is lost for the user.

This is pattern matching, not anonymisation: employer names, schools, cities,
nicknames and identifiers in unusual formats can still pass through.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

import heuristics

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_LINKEDIN = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/[^\s|,;)]+", re.I)
_GITHUB = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[^\s|,;)]+", re.I)
_URL = re.compile(r"(?:https?://|www\.)[^\s|,;)]+", re.I)

# Dates come first in the alternation so that they are consumed and kept.
# A separator never spans lines, so numbers on consecutive lines are not merged.
_PHONE = re.compile(
    r"(?<![\w.])(?:"
    r"(?P<date>(?:\d{1,2}[./-]){1,2}(?:19|20)\d{2}(?![-.]?\d)|(?:19|20)\d{2}(?=[ \t]*-?[ \t]*(?:19|20)\d{2}(?!\d)))"
    r"|\+?\(?\d(?:[ \t.()/-]{0,3}\d){9,14}(?!\w))"
)
_LABELLED_PHONE = re.compile(
    r"(\b(?:phone|mobile|tel(?:ephone)?|cell|whatsapp|contact(?:[ \t]+(?:no|number))?)\b\.?[ \t]*[:-][ \t]*)"
    r"\+?\(?\d[\d \t.()/-]{4,20}\d",
    re.I,
)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")

# "Label: value" details that are personal or are protected attributes.
_PERSONAL_DETAIL = re.compile(
    r"(?P<label>(?:^|[|\t]|[ ]{2,})[ \t]*"
    r"(?:date[ \t]+of[ \t]+birth|birth[ \t]*date|d\.?o\.?b\.?|age|gender|sex|marital[ \t]+status|"
    r"nationality|citizenship|religion|caste|ethnicity|race|(?:father|mother|spouse)(?:['\u2019]?s)?[ \t]+name|"
    r"passport(?:[ \t]+(?:no|number))?|(?:(?:home|permanent|current|residential|postal)[ \t]+)?address)"
    r"\.?(?:[ \t]*:[ \t]*|[ \t]+-[ \t]+))"
    r"(?P<value>[^|\t\n]+?)(?=[ ]{2,}|[|\t]|$)",
    re.I | re.M,
)

# A headline such as "Senior Cloud Engineer" must not be mistaken for a name.
_JOB_TITLE = re.compile(
    r"\b(?:engineer(?:ing)?|developer|architect|manager|consultant|analyst|administrator|specialist|"
    r"director|scientist|designer|lead|head|officer|intern|programmer|tester|devops|sre|cloud|software)\b",
    re.I,
)

NAME_TOKEN = "[NAME]"  # noqa: S105  # nosec B105


@dataclass
class RedactedResume:
    """Redacted text plus the contact details that were kept on this machine."""

    text: str
    name: str = ""
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    github_url: str = ""
    counts: Counter[str] = field(default_factory=Counter)

    def restore_name(self, value: str) -> str:
        """Undo name redaction in a returned field, e.g. "[NAME] Consulting Ltd"."""
        return value.replace(NAME_TOKEN, self.name) if self.name else value


def redact_resume(text: str) -> RedactedResume:
    """Replace personal identifiers in `text` with placeholders such as [EMAIL]."""
    email = heuristics.extract_email(text)
    out = RedactedResume(
        text=text,
        name=_find_name(text, email),
        email=email,
        linkedin_url=heuristics.extract_linkedin_url(text),
        github_url=heuristics.extract_github_url(text),
    )

    out.text, out.counts["email"] = _EMAIL.subn("[EMAIL]", out.text)
    for kind, pattern in (("linkedin", _LINKEDIN), ("github", _GITHUB), ("url", _URL)):
        out.text, out.counts[kind] = pattern.subn(f"[{kind.upper()}]", out.text)
    out.text, out.counts["personal_detail"] = _PERSONAL_DETAIL.subn(r"\g<label>[REDACTED]", out.text)
    _redact_phones(out)
    if out.name:
        name_re = r"\s+".join(re.escape(part) for part in out.name.split())
        out.text, out.counts["name"] = re.subn(rf"(?<!\w){name_re}(?!\w)", NAME_TOKEN, out.text, flags=re.I)

    out.counts = +out.counts  # drop zero entries
    return out


def _find_name(text: str, email: str) -> str:
    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    name = heuristics.extract_name([ln for ln in lines[:10] if not _JOB_TITLE.search(re.split(r"[|,(]", ln)[0])], email)
    return "" if name == "Unknown" else name


def _redact_phones(out: RedactedResume) -> None:
    def _labelled(match: re.Match[str]) -> str:
        out.phone = out.phone or match.group(0)[len(match.group(1)) :].strip()
        out.counts["phone"] += 1
        return f"{match.group(1)}[PHONE]"

    def _unlabelled(match: re.Match[str]) -> str:
        number = match.group(0)
        if match.group("date"):
            return number
        if not number.startswith("+") and len(_YEAR.findall(number)) >= 2:
            return number  # a date range such as "2019 - 10 2020"
        out.phone = out.phone or number.strip()
        out.counts["phone"] += 1
        return "[PHONE]"

    out.text = _LABELLED_PHONE.sub(_labelled, out.text)
    out.text = _PHONE.sub(_unlabelled, out.text)
