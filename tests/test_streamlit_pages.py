"""Render the Streamlit pages that read verification and pipeline models."""

from __future__ import annotations

from pathlib import Path

import pytest

import pipeline
from models import (
    CertVerification,
    CompanyVerification,
    LinkedInVerification,
    VerificationResults,
)
from pipeline import Stage

testing = pytest.importorskip("streamlit.testing.v1")
PAGES = Path(__file__).resolve().parent.parent / "pages"


def _markdown(at) -> str:
    return "\n".join(m.value for m in at.markdown)


def test_results_page_renders_verification(sample_score):
    sample_score.verification = VerificationResults(
        companies=[CompanyVerification("Acme", True, "Wikipedia", "", "SME", None, "Active", 0.8, "")],
        certifications=[CertVerification("CKA", "CNCF", True, "", True, "")],
        linkedin=LinkedInVerification("https://linkedin.com/in/x", True, "", "", "", "High", 0.9, [], ""),
    )
    at = testing.AppTest.from_file(str(PAGES / "4_Results.py"), default_timeout=30)
    at.session_state["scored_candidates"] = [sample_score]
    at.run()
    assert not at.exception
    assert "**Acme** (Wikipedia)" in _markdown(at)
    assert "**CKA** (CNCF)" in _markdown(at)


def test_pipeline_page_shows_metrics_and_board(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "_DB_PATH", tmp_path / "pipeline.db")
    pipeline.add_candidate(name="Sample Person", email="", source_file="a.pdf", stage=Stage.SCORED)
    pipeline.add_candidate(name="Booked Person", stage=Stage.INTERVIEW)
    pipeline.add_candidate(name="Closed Person", stage=Stage.HIRED)
    at = testing.AppTest.from_file(str(PAGES / "5_Pipeline.py"), default_timeout=30)
    at.run()
    assert not at.exception
    assert not at.warning
    assert {m.label: m.value for m in at.metric}["Total"] == "3"
    assert "Scored (1)" in _markdown(at)
    assert "Interview Scheduled (1)" in _markdown(at)
    assert "Hired (1)" in _markdown(at)
    assert "Sample Person" in _markdown(at)
