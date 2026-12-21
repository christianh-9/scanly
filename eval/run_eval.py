"""Runs the eval cases against the real analysis pipeline (real Gemini calls, so run it by hand).

    server/.venv/bin/python eval/run_eval.py run --label baseline          # all cases, 3 runs each
    server/.venv/bin/python eval/run_eval.py run --runs 1 --cases planted-typos,planted-dense
    server/.venv/bin/python eval/run_eval.py compare eval/results/A.json eval/results/B.json
    server/.venv/bin/python eval/run_eval.py rescore eval/results/A.json   # after editing patterns in cases.py

Calls /api/analyze in-process with the Redis cache off, so every run reaches Gemini.
Uses EVAL_GEMINI_API_KEY from server/.env if set (so production's quota is untouched), else GEMINI_API_KEY.
"""

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "eval"))

from benchmark import parse_server_timing  # noqa: E402
from cases import CASES, JOBS, flagged, resume_path  # noqa: E402

RESULTS = ROOT / "eval" / "results"
CATEGORIES = ["overallScore", "ATS", "toneAndStyle", "content", "structure", "skills"]


def score(feedback: dict, category: str) -> int:
    return (
        feedback[category]
        if category == "overallScore"
        else feedback[category]["score"]
    )


def run_once(api, case) -> dict:
    case_id, resume, job, expect, planted, absent = case
    title, description = JOBS[job]
    with open(resume_path(resume), "rb") as f:
        files = {"resume": (f"{resume}.pdf", f.read(), "application/pdf")}
    start = time.perf_counter()
    r = api.post(
        "/api/analyze",
        files=files,
        data={"jobTitle": title, "jobDescription": description},
    )
    seconds = time.perf_counter() - start
    if r.status_code != 200:
        return {"error": f"{r.status_code}: {r.text[:200]}", "seconds": seconds}

    feedback = r.json()
    steps, descs = parse_server_timing(r.headers.get("server-timing", ""))
    tokens = (
        dict(kv.split("=") for kv in descs.get("tokens", "").split())
        if descs.get("tokens")
        else {}
    )
    kept, suggested = (int(x) for x in descs.get("rewrites", "0/0").split("/"))
    return {
        "seconds": round(seconds, 3),
        "gemini_seconds": round(steps.get("gemini", 0), 3),
        "tokens_in": int(tokens.get("in", 0)),
        "tokens_out": int(tokens.get("out", 0)),
        "model": descs.get("model"),
        "hedged": int(descs.get("hedged", 0)),
        "fallback": descs.get("fallback"),
        "rewrites_kept": kept,  # passed the server's made-up-quote/number check
        "rewrites_suggested": suggested,
        "scores": {c: score(feedback, c) for c in CATEGORIES},
        "flagged": {i: flagged(feedback, i) for i in planted},
        "false_alarms": {i: flagged(feedback, i) for i in absent},
        "feedback": feedback,  # kept so misses can be read and the patterns improved
    }


def summarize(cases: list[dict]) -> dict:
    """Headline numbers from a run's per-case results."""
    ok = [(c, r) for c in cases for r in c["runs"] if "error" not in r]

    spread = {}
    for cat in CATEGORIES:
        per_case = [
            [r["scores"][cat] for r in c["runs"] if "error" not in r] for c in cases
        ]
        per_case = [s for s in per_case if len(s) > 1]
        spread[cat] = {
            "mean_stdev": round(
                statistics.mean(statistics.pstdev(s) for s in per_case), 2
            )
            if per_case
            else None,
            "max_range": max((max(s) - min(s) for s in per_case), default=None),
        }

    hits = [hit for _, r in ok for hit in r["flagged"].values()]
    alarms = [hit for _, r in ok for hit in r["false_alarms"].values()]
    in_range = [
        lo <= r["scores"][cat] <= hi
        for c, r in ok
        for cat, (lo, hi) in c["expect"].items()
    ]
    seconds = sorted(r["seconds"] for _, r in ok)

    def rate(xs):
        return {
            "hits": sum(xs),
            "total": len(xs),
            "rate": round(sum(xs) / len(xs), 3) if xs else None,
        }

    return {
        "analyses": len(ok),
        "errors": sum("error" in r for c in cases for r in c["runs"]),
        "score_spread": spread,
        "issue_detection": rate(hits),
        "false_alarms": rate(alarms),
        "score_in_expected_range": rate(in_range),
        "median_seconds": round(statistics.median(seconds), 2) if seconds else None,
        "p90_seconds": round(
            statistics.quantiles(seconds, n=10, method="inclusive")[-1], 2
        )
        if len(seconds) > 1
        else None,
        "avg_tokens_in": round(statistics.mean(r["tokens_in"] for _, r in ok))
        if ok
        else None,
        "avg_tokens_out": round(statistics.mean(r["tokens_out"] for _, r in ok))
        if ok
        else None,
        "hedged_calls": sum(r["hedged"] for _, r in ok),
        # share of Gemini's rewrites the server dropped for a misquote or a made-up number
        "rewrites_dropped": rate(
            [i >= r.get("rewrites_kept", 0) for _, r in ok for i in range(r.get("rewrites_suggested", 0))]
        ),
        # share of reviews that show at least one rewrite
        "reviews_with_rewrites": rate([r.get("rewrites_kept", 0) > 0 for _, r in ok]),
    }


def print_summary(s: dict) -> None:
    print(f"\n{s['analyses']} analyses, {s['errors']} errors")
    print("score spread across runs (mean stdev / max range):")
    for cat, v in s["score_spread"].items():
        print(f"  {cat:14} {v['mean_stdev']} / {v['max_range']}")
    for key in ("issue_detection", "false_alarms", "score_in_expected_range"):
        v = s[key]
        print(f"{key}: {v['hits']}/{v['total']} ({v['rate']})")
    print(f"latency median {s['median_seconds']}s, p90 {s['p90_seconds']}s")
    print(
        f"tokens avg in {s['avg_tokens_in']}, out {s['avg_tokens_out']}; hedged calls {s['hedged_calls']}"
    )
    for key in ("rewrites_dropped", "reviews_with_rewrites"):
        if key in s:
            v = s[key]
            print(f"{key}: {v['hits']}/{v['total']} ({v['rate']})")


def run(args) -> None:
    from dotenv import dotenv_values

    # Use a separate key when there is one, so eval runs can't use up production's daily quota.
    # Set before importing main, which reads GEMINI_API_KEY (and won't override a set variable).
    eval_key = os.environ.get("EVAL_GEMINI_API_KEY") or dotenv_values(ROOT / "server" / ".env").get("EVAL_GEMINI_API_KEY")
    if eval_key:
        os.environ["GEMINI_API_KEY"] = eval_key
    print("using", "EVAL_GEMINI_API_KEY" if eval_key else "GEMINI_API_KEY (shared with production)", flush=True)

    import main
    from fastapi.testclient import TestClient

    main.cache = None  # every run must reach Gemini
    chosen = [c for c in CASES if not args.cases or c[0] in args.cases.split(",")]
    missing = [c[1] for c in chosen if not resume_path(c[1]).exists()]
    if missing:
        sys.exit(f"missing PDFs {missing}; run: server/.venv/bin/python eval/cases.py")

    # one client for the whole run: a TestClient outside `with` starts a new event loop per request,
    # which breaks the Gemini client's connection pool
    with TestClient(main.app) as api:
        results = []
        for case in chosen:
            runs = []
            for i in range(args.runs):
                if results or runs:
                    time.sleep(args.interval)  # stay under Gemini's rate limit
                r = run_once(api, case)
                runs.append(r)
                print(
                    f"{case[0]} run {i + 1}: "
                    + (
                        r["error"]
                        if "error" in r
                        else f"overall {r['scores']['overallScore']} in {r['seconds']:.1f}s, flagged {r['flagged']}"
                    ),
                    flush=True,  # show progress live, even when output is piped
                )
            results.append(
                {
                    "id": case[0],
                    "resume": case[1],
                    "job": case[2],
                    "expect": case[3],
                    "runs": runs,
                }
            )

    sha = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    ).stdout.strip()
    out = {
        "label": args.label,
        "date": datetime.now().isoformat(timespec="seconds"),
        "git": sha,
        "models": main.MODELS,
        "runs": args.runs,
        "summary": summarize(results),
        "cases": results,
    }
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{datetime.now():%Y-%m-%d-%H%M}-{args.label}.json"
    path.write_text(json.dumps(out, indent=1))
    print_summary(out["summary"])
    print(f"\nsaved {path.relative_to(ROOT)}")


def rescore(args) -> None:
    """Re-match saved reviews after editing the patterns in cases.py, so old and new runs stay comparable."""
    path = Path(args.file)
    data = json.loads(path.read_text())
    for case in data["cases"]:
        for r in case["runs"]:
            if "error" not in r:
                r["flagged"] = {i: flagged(r["feedback"], i) for i in r["flagged"]}
                r["false_alarms"] = {i: flagged(r["feedback"], i) for i in r["false_alarms"]}
    data["summary"] = summarize(data["cases"])
    path.write_text(json.dumps(data, indent=1))
    print_summary(data["summary"])


def compare(args) -> None:
    a, b = (json.loads(Path(p).read_text()) for p in (args.a, args.b))
    sa, sb = a["summary"], b["summary"]
    print(f"{'':28}{a['label']:>14}{b['label']:>14}")
    rows = [
        (
            f"spread {c}",
            sa["score_spread"][c]["mean_stdev"],
            sb["score_spread"][c]["mean_stdev"],
        )
        for c in CATEGORIES
    ]
    rows += [
        (k, sa.get(k, {}).get("rate"), sb.get(k, {}).get("rate"))
        for k in ("issue_detection", "false_alarms", "score_in_expected_range",
                  "rewrites_dropped", "reviews_with_rewrites")
    ]
    rows += [
        (k, sa[k], sb[k])
        for k in (
            "median_seconds",
            "p90_seconds",
            "avg_tokens_in",
            "avg_tokens_out",
            "errors",
        )
    ]
    for name, x, y in rows:
        print(f"{name:28}{str(x):>14}{str(y):>14}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--label", default="run")
    r.add_argument(
        "--runs", type=int, default=3, help="runs per case, for score spread"
    )
    r.add_argument(
        "--interval",
        type=float,
        default=5,
        help="seconds between analyses (Gemini rate limit)",
    )
    r.add_argument("--cases", help="comma-separated case ids; default all")
    sub.add_parser("rescore").add_argument("file")
    c = sub.add_parser("compare")
    c.add_argument("a")
    c.add_argument("b")
    args = parser.parse_args()
    {"run": run, "rescore": rescore, "compare": compare}[args.cmd](args)
