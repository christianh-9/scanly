"""Checks the eval's own logic. No Gemini calls: server/.venv/bin/pytest eval"""

import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("GEMINI_API_KEY", "test")
sys.path.insert(0, str(Path(__file__).parent))

import run_eval  # noqa: E402
from cases import CASES, ISSUES, JOBS, PLANTED_RESUMES, flagged  # noqa: E402


def review(*tips):
    section = {"score": 70, "tips": list(tips)}
    return {"overallScore": 70, **{k: section for k in ("ATS", "toneAndStyle", "content", "structure", "skills")}}


def improve(text):
    return {"type": "improve", "tip": text, "explanation": ""}


def test_flags_improve_tip_matching_the_issue():
    assert flagged(review(improve("Quantify your impact")), "missing_metrics")


def test_ignores_praise_mentioning_the_issue():
    assert not flagged(review({"type": "good", "tip": "Great use of metrics"}), "missing_metrics")


def test_reads_explanation_too():
    tip = {"type": "improve", "tip": "Proofread", "explanation": "Fix the misspelled words."}
    assert flagged(review(tip), "spelling")


def test_go_means_the_language_not_the_verb():
    assert flagged(review(improve("Add Go to your skills")), "missing_skill")
    assert not flagged(review(improve("Go further with results")), "missing_skill")


def test_cases_are_consistent():
    ids = [c[0] for c in CASES]
    assert len(ids) == len(set(ids))
    planted_names = {name for name, _ in PLANTED_RESUMES}
    for case_id, resume, job, expect, planted, absent in CASES:
        assert job in JOBS, case_id
        assert set(planted) | set(absent) <= set(ISSUES), case_id
        assert not set(planted) & set(absent), case_id
        assert set(expect) <= set(run_eval.CATEGORIES), case_id
        assert all(0 <= lo <= hi <= 100 for lo, hi in expect.values()), case_id
    # every planted resume is used by a case that expects its problem
    assert planted_names <= {c[1] for c in CASES if c[4]}
    for pattern in ISSUES.values():
        re.compile(pattern)


def fake_run(overall_scores, flagged_hits, seconds):
    return [{"seconds": s, "tokens_in": 1000, "tokens_out": 400, "hedged": 0,
             "scores": {c: o for c in run_eval.CATEGORIES}, "flagged": {"x": hit}, "false_alarms": {}}
            for o, hit, s in zip(overall_scores, flagged_hits, seconds)]


def test_summary_math():
    cases = [
        {"expect": {"overallScore": (70, 100)}, "runs": fake_run([80, 82, 84], [True, True, False], [1, 2, 3])},
        {"expect": {"overallScore": (0, 50)}, "runs": fake_run([60, 60], [True, True], [4, 5]) + [{"error": "503", "seconds": 9}]},
    ]
    s = run_eval.summarize(cases)
    assert s["analyses"] == 5 and s["errors"] == 1
    spread = s["score_spread"]["overallScore"]
    assert spread["max_range"] == 4
    assert spread["mean_stdev"] == round((1.63299 + 0) / 2, 2)
    assert s["issue_detection"] == {"hits": 4, "total": 5, "rate": 0.8}
    assert s["score_in_expected_range"] == {"hits": 3, "total": 5, "rate": 0.6}
    assert s["median_seconds"] == 3


def test_run_once_through_the_real_pipeline_with_fake_gemini(monkeypatch, tmp_path):
    import main
    from fastapi.testclient import TestClient

    tips = [improve("Quantify your impact with numbers")]
    section = {"score": 60, "tips": [{**t, "explanation": "e"} for t in tips]}
    reply = {"overallScore": 55, "ATS": {"score": 50, "tips": tips},
             **{k: section for k in ("toneAndStyle", "content", "structure", "skills")}}

    async def generate_content(**_):
        return SimpleNamespace(text=json.dumps(reply))

    monkeypatch.setattr(main, "client", SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))))
    monkeypatch.setattr(main, "cache", None)
    pdf = tmp_path / "r.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(run_eval, "resume_path", lambda _: pdf)

    case = ("t", "r", "fullstack", {"overallScore": (0, 60)}, ["missing_metrics"], ["spelling"])
    r = run_eval.run_once(TestClient(main.app), case)
    assert r["scores"]["overallScore"] == 55
    assert r["flagged"] == {"missing_metrics": True}
    assert r["false_alarms"] == {"spelling": False}
