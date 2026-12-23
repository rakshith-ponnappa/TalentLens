"""Resumes, pasted text and upload names are untrusted input."""

from __future__ import annotations

import time

import pytest

from heuristics import extract_experience_range
from jd_analyzer import analyze_jd_text, upload_path
from llm_client import NoLLMKeyError
from verifier_linkedin import is_linkedin_url, verify_linkedin


def test_pasted_path_is_not_read(tmp_path, monkeypatch):
    def _raise(*_args, **_kwargs):
        raise NoLLMKeyError("no key")

    monkeypatch.setattr("jd_analyzer.call_llm_json", _raise)
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET", encoding="utf-8")
    assert analyze_jd_text(str(secret)).raw_text == str(secret)


@pytest.mark.parametrize("name", ["cv.pdf", "../../cv.pdf", "/etc/cv.pdf", "..\\..\\cv.pdf", "C:\\x\\cv.pdf"])
def test_upload_stays_in_its_folder(tmp_path, name):
    assert upload_path(tmp_path, name) == tmp_path / "cv.pdf"


@pytest.mark.parametrize("name", ["", "..", "a/..", "a/"])
def test_upload_without_a_file_name_is_rejected(tmp_path, name):
    with pytest.raises(ValueError):
        upload_path(tmp_path, name)


@pytest.mark.parametrize(
    "url", ["https://www.linkedin.com/in/alex", "https://in.linkedin.com/in/alex", "linkedin.com/in/alex"]
)
def test_linkedin_urls_are_accepted(url):
    assert is_linkedin_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/?linkedin.com",
        "https://evil.example/linkedin.com/in/alex",
        "https://linkedin.com.evil.example/in/alex",
        "https://notlinkedin.com/in/alex",
        "https://linkedin.com@evil.example/in/alex",
        "https://evil.example\\@linkedin.com/in/alex",
        "file://linkedin.com/etc/passwd",
        "",
    ],
)
def test_other_hosts_are_never_requested(monkeypatch, url):
    def _fail(*_args, **_kwargs):
        raise AssertionError("no request expected")

    monkeypatch.setattr("verifier_linkedin.requests.get", _fail)
    assert not is_linkedin_url(url)
    assert verify_linkedin(url).url_resolves is False


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5-8 years", (5.0, 8.0)),
        ("5 to 8 years of experience", (5.0, 8.0)),
        ("10+ years", (10.0, 0.0)),
        ("minimum of 7 years", (7.0, 0.0)),
        ("at least 3 years", (3.0, 0.0)),
        ("4 years of experience", (4.0, 0.0)),
        ("experience of 6 years", (6.0, 0.0)),
        ("no number", (0.0, 0.0)),
    ],
)
def test_experience_range(text, expected):
    assert extract_experience_range(text) == expected


def test_experience_range_is_fast_on_long_digit_runs():
    start = time.perf_counter()
    extract_experience_range("9" * 200_000)
    assert time.perf_counter() - start < 2
