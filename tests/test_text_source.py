"""Tests for JD / resume input handling and the LLM client wrapper."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

import llm_client
from config import load_config
from jd_analyzer import analyze_jd, resolve_source_path
from llm_client import NoLLMKeyError
from resume_parser import parse_resume


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    def _raise(*_args, **_kwargs):
        raise NoLLMKeyError("no key")

    monkeypatch.setattr("jd_analyzer.call_llm_json", _raise)
    monkeypatch.setattr("resume_parser.call_llm_json", _raise)


def test_long_pasted_jd_is_treated_as_text():
    text = "Senior Cloud Engineer\n5+ years experience\nRequirements:\n- Terraform\n" + "- AWS, Python\n" * 400
    jd = analyze_jd(text)
    assert jd.raw_text == text
    assert "terraform" in jd.required_skills


def test_long_single_line_is_treated_as_text():
    assert resolve_source_path("terraform " * 200) is None
    assert resolve_source_path("x" * 400) is None  # over the 255 byte file name limit


def test_long_pasted_resume_is_treated_as_text():
    candidate = parse_resume("Alex Doe\nalex@example.com\n" + "Python and AWS\n" * 400)
    assert candidate.source_file == "pasted_text"
    assert "python" in candidate.skills


def test_missing_document_is_an_error_not_a_resume():
    with pytest.raises(FileNotFoundError):
        parse_resume("does_not_exist.pdf")


def test_text_file_is_read(tmp_path):
    f = tmp_path / "cv.txt"
    f.write_text("Alex Doe\nTerraform", encoding="utf-8")
    assert resolve_source_path(str(f)) == f
    assert parse_resume(str(f)).raw_text == "Alex Doe\nTerraform"


@pytest.mark.parametrize(
    ("configured", "expected"),
    [("gpt-4o", llm_client._ANTHROPIC_DEFAULT_MODEL), ("claude-opus-5-6", "claude-opus-5-6")],
)
def test_anthropic_model_selection(monkeypatch, configured, expected):
    calls = {}

    class FakeClient:
        def __init__(self, api_key):
            self.messages = self

        def create(self, **kwargs):
            calls.update(kwargs)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text='{"ok": true}')])

    fake = SimpleNamespace(Anthropic=FakeClient, AuthenticationError=RuntimeError)
    monkeypatch.setitem(sys.modules, "anthropic", fake)
    cfg = load_config()
    cfg.llm_provider, cfg.anthropic_api_key, cfg.llm_model = "anthropic", "test", configured
    assert llm_client.call_llm_json("p", "s", cfg) == {"ok": True}
    assert calls["model"] == expected
