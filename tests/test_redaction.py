"""Tests for PII redaction before LLM calls. All people and numbers are made up."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

import main
import resume_parser
from config import load_config
from llm_client import NoLLMKeyError
from redaction import redact_resume
from resume_parser import parse_resume

RESUME = """Alex Doe
Senior Cloud Engineer
Austin, TX
alex.doe@example.com | +1 (555) 010-4477 | linkedin.com/in/alexdoe | https://github.com/alexdoe
Portfolio: https://alexdoe.example.com/work
Date of Birth: 04/05/1990  Gender: Male
Nationality: Exampleland | Skills: Python, Terraform

EXPERIENCE
Cloud Engineer, Acme Corp
01/2019 - 03/2021
Alex Doe led a migration of 120 servers to AWS and cut cost by 30%.

EDUCATION
Bachelor of Science, Example University, 2016
"""

SECRETS = [
    "Alex Doe",
    "alex.doe",
    "alexdoe",
    "010-4477",
    "04/05/1990",
    "Male",
    "Exampleland",
]


def test_identifiers_are_removed_and_evidence_is_kept():
    out = redact_resume(RESUME)
    for secret in SECRETS:
        assert secret not in out.text
    for kept in ("Python, Terraform", "01/2019 - 03/2021", "120 servers", "Acme Corp", "Example University, 2016"):
        assert kept in out.text
    assert out.counts == {
        "email": 1,
        "phone": 1,
        "linkedin": 1,
        "github": 1,
        "url": 1,
        "personal_detail": 3,
        "name": 2,
    }


def test_contact_details_stay_available_locally():
    out = redact_resume(RESUME)
    assert (out.name, out.email, out.phone) == ("Alex Doe", "alex.doe@example.com", "+1 (555) 010-4477")
    assert out.linkedin_url.endswith("/in/alexdoe")
    assert out.github_url == "https://github.com/alexdoe"


@pytest.mark.parametrize(
    "number",
    ["+91 98765 43210", "+44 20 7946 0958", "(555) 010-4477", "555.010.4477", "+971-50-123-4567", "Mobile: 010 4477"],
)
def test_phone_formats(number):
    out = redact_resume(f"Contact\n{number}\nPython")
    assert "[PHONE]" in out.text
    assert out.counts["phone"] == 1
    assert out.phone == number.removeprefix("Mobile: ")


@pytest.mark.parametrize(
    "line",
    [
        "2018 - 2021",
        "01/2019 - 03/2021",
        "01.02.2019 - 03.04.2021",
        "2016 2018 2020",
        "03/2021-05/2022",
        "Jan 2019 - 10 2020",
        "Managed 1,200 hosts across 14 regions",
        "Kubernetes 1.29, Python 3.12, Terraform 1.9",
        "Agent: Datadog, language: Go",
    ],
)
def test_dates_versions_and_metrics_are_not_redacted(line):
    out = redact_resume(f"Summary\n{line}")
    assert line in out.text


def test_job_title_on_the_first_line_is_not_taken_for_the_name():
    out = redact_resume("Senior Cloud Engineer\nAlex Doe\nCloud work")
    assert out.name == "Alex Doe"
    assert "Senior Cloud Engineer" in out.text


def test_text_without_identifiers_is_unchanged():
    text = "Skills\nPython, Terraform, AWS\n"
    out = redact_resume(text)
    assert out.text == text
    assert not out.counts


@pytest.fixture
def llm(monkeypatch):
    """Record the prompt and answer the way a model would that copies the placeholders."""
    prompts: list[str] = []

    def _fake(prompt, _system, _cfg):
        prompts.append(prompt)
        return {
            "name": "[NAME]",
            "email": "[EMAIL]",
            "phone": "[PHONE]",
            "linkedin_url": "[LINKEDIN]",
            "github_url": "[GITHUB]",
            "location": "Austin, TX",
            "skills": ["Python"],
            "experience": [{"company": "[NAME] Consulting", "title": "Cloud Engineer"}],
        }

    monkeypatch.setattr(resume_parser, "call_llm_json", _fake)
    return prompts


def test_llm_prompt_is_redacted_and_profile_is_complete(llm):
    cfg = load_config()
    cfg.redact_pii = True
    candidate = parse_resume(RESUME, cfg)
    assert not [secret for secret in SECRETS if secret in llm[0]]
    assert (candidate.name, candidate.email) == ("Alex Doe", "alex.doe@example.com")
    assert candidate.phone == "+1 (555) 010-4477"
    assert candidate.github_url == "https://github.com/alexdoe"
    assert candidate.location == "Austin, TX"
    assert candidate.experience[0].company == "Alex Doe Consulting"
    assert candidate.raw_text == RESUME


def test_redaction_can_be_switched_off(llm):
    cfg = load_config()
    cfg.redact_pii = False
    assert parse_resume(RESUME, cfg).name == "[NAME]"
    assert RESUME in llm[0]


@pytest.mark.parametrize(("value", "expected"), [(None, True), ("true", True), ("false", False), ("0", False)])
def test_redaction_setting(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("LLM_REDACT_PII", raising=False)
    else:
        monkeypatch.setenv("LLM_REDACT_PII", value)
    assert load_config().redact_pii is expected


def test_heuristic_fallback_still_sees_the_full_text(monkeypatch):
    def _raise(*_args):
        raise NoLLMKeyError("no key")

    monkeypatch.setattr(resume_parser, "call_llm_json", _raise)
    assert parse_resume(RESUME).email == "alex.doe@example.com"


def test_redact_command_prints_what_would_be_sent(tmp_path):
    resume = tmp_path / "cv.txt"
    resume.write_text(RESUME, encoding="utf-8")
    result = CliRunner().invoke(main.app, ["redact", str(resume)])
    assert result.exit_code == 0
    assert "[NAME]" in result.stdout
    assert "Alex Doe" not in result.stdout
    assert CliRunner().invoke(main.app, ["redact", "missing.pdf"]).exit_code == 1
