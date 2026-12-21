"""Run from server/ with .venv/bin/pytest. Gemini is mocked."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ.setdefault(
    "ALLOWED_ORIGINS", "https://scanly.example/, https://other.example"
)
from fastapi.testclient import TestClient
from google.genai import errors

import main

SECTION = {"score": 80, "tips": [{"type": "good", "tip": "t", "explanation": "e"}]}
GOOD = {
    "overallScore": 75,
    "ATS": {"score": 70, "tips": [{"type": "improve", "tip": "t"}]},
    "toneAndStyle": SECTION,
    "content": SECTION,
    "structure": SECTION,
    "skills": SECTION,
}
PDF = {"resume": ("r.pdf", b"%PDF-1.4", "application/pdf")}
BUSY = errors.ServerError(
    503, {"error": {"code": 503, "message": "busy", "status": "UNAVAILABLE"}}
)

api = TestClient(main.app)


@pytest.fixture
def fake_gemini(monkeypatch):
    """Swap in a fake generate_content."""
    monkeypatch.setattr(main, "RETRY_DELAY", 0)

    def install(generate_content):
        fake = SimpleNamespace(
            aio=SimpleNamespace(
                models=SimpleNamespace(generate_content=generate_content)
            )
        )
        monkeypatch.setattr(main, "client", fake)

    return install


def replies(text):
    async def generate_content(**_):
        return SimpleNamespace(text=text)

    return generate_content


def test_valid_analysis(fake_gemini):
    fake_gemini(replies(json.dumps(GOOD)))
    r = api.post("/api/analyze", files=PDF, data={"jobTitle": "Dev"})
    assert r.status_code == 200, r.text
    # from the model (75), not the section average (78)
    assert r.json()["overallScore"] == 75


def test_server_timing_header(fake_gemini):
    fake_gemini(replies(json.dumps(GOOD)))
    timing = api.post("/api/analyze", files=PDF).headers["server-timing"]
    for step in ("validate;dur=", "gemini;dur=", "parse;dur="):
        assert step in timing, timing
    assert f'model;desc="{main.MODELS[0]}"' in timing


def test_rejects_non_pdf():
    r = api.post("/api/analyze", files={"resume": ("r.txt", b"hi", "text/plain")})
    assert r.status_code == 400


def test_malformed_ai_output_is_502(fake_gemini):
    fake_gemini(replies('{"overallScore": "not json schema"}'))
    assert api.post("/api/analyze", files=PDF).status_code == 502


def test_falls_back_when_primary_model_stays_busy(fake_gemini):
    calls = []

    async def primary_down(model, **_):
        calls.append(model)
        if model == main.MODELS[0]:
            raise BUSY
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(primary_down)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 200
    n = len(main.GROUPS)
    assert calls.count(main.MODELS[0]) == n * (1 + main.RETRIES)
    assert calls.count(main.MODELS[1]) == n
    timing = r.headers["server-timing"]
    assert f'model;desc="{main.MODELS[1]}"' in timing
    assert f"{main.MODELS[0]}:503" in timing.split('fallback;desc="')[1]


def test_momentary_busy_is_retried_on_same_model(fake_gemini):
    calls = []

    async def busy_once(model, **_):
        calls.append(model)
        if len(calls) == 1:
            raise BUSY
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(busy_once)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 200
    assert main.MODELS[1] not in calls
    timing = r.headers["server-timing"]
    assert "fallback" not in timing
    assert 'retries;desc="1"' in timing


def test_no_fallback_entry_when_primary_answers(fake_gemini):
    fake_gemini(replies(json.dumps(GOOD)))
    assert (
        "fallback" not in api.post("/api/analyze", files=PDF).headers["server-timing"]
    )


def test_pinned_single_model_busy_is_503_not_silent_fallback(fake_gemini, monkeypatch):
    # pinned for benchmarks: should fail, not switch models
    monkeypatch.setattr(main, "MODELS", ["gemini-flash-latest"])
    calls = []

    async def busy(model, **_):
        calls.append(model)
        raise BUSY

    fake_gemini(busy)
    assert api.post("/api/analyze", files=PDF).status_code == 503
    assert calls == ["gemini-flash-latest"] * (len(main.GROUPS) * (1 + main.RETRIES))


def test_all_models_busy_is_friendly_503(fake_gemini):
    async def busy(**_):
        raise BUSY

    fake_gemini(busy)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 503
    assert "overloaded" in r.json()["detail"]


def test_health():
    assert api.get("/api/health").json() == {"ok": True}


def test_health_accepts_head_for_uptime_monitors():
    assert api.head("/api/health").status_code == 200


@pytest.mark.parametrize(
    "origin, allowed",
    [
        ("https://scanly.example", True),  # env var has a trailing slash
        ("https://other.example", True),
        ("https://evil.example", False),
    ],
)
def test_cors(origin, allowed):
    r = api.options(
        "/api/analyze",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
    )
    assert (r.headers.get("access-control-allow-origin") == origin) is allowed


# text extraction


def make_pdf(*pages: str) -> bytes:
    """Real PDF in memory. An empty string gives a page with no text."""
    import pymupdf

    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(72, 72, 540, 720), text)
    return doc.tobytes()


def test_extract_text_single_page():
    assert (
        main.extract_text(make_pdf("Jane Doe, Software Engineer"))
        == "Jane Doe, Software Engineer"
    )


def test_extract_text_keeps_pages_apart():
    text = main.extract_text(make_pdf("Page one ends here", "Page two starts here"))
    assert "Page one ends here" in text and "Page two starts here" in text
    assert "herePage" not in text


def test_extract_text_no_text_layer_returns_empty():
    assert main.extract_text(make_pdf("")) == ""


def test_extract_text_corrupt_pdf_raises():
    with pytest.raises(Exception):
        main.extract_text(b"%PDF-1.4 this is not really a pdf")


def capture(monkeypatch_target):
    """Fake Gemini that remembers what it was sent."""
    sent = {}

    async def generate_content(contents, **_):
        sent["contents"] = contents
        return SimpleNamespace(text=json.dumps(GOOD))

    monkeypatch_target(generate_content)
    return sent


RESUME = (
    "Jane Doe. Software Engineer at Acme building React and Python services. " * 5
)  # longer than MIN_TEXT_CHARS


def test_text_resume_sends_text_not_pdf(fake_gemini):
    sent = capture(fake_gemini)
    r = api.post(
        "/api/analyze", files={"resume": ("r.pdf", make_pdf(RESUME), "application/pdf")}
    )
    assert r.status_code == 200
    first = sent["contents"][0]
    assert isinstance(first, str) and "Jane Doe" in first
    assert 'input;desc="text"' in r.headers["server-timing"]
    assert "extract;dur=" in r.headers["server-timing"]


def test_scanned_resume_falls_back_to_pdf(fake_gemini):
    sent = capture(fake_gemini)
    r = api.post(
        "/api/analyze", files={"resume": ("r.pdf", make_pdf(""), "application/pdf")}
    )
    assert r.status_code == 200
    assert not isinstance(sent["contents"][0], str)
    assert 'input;desc="pdf"' in r.headers["server-timing"]


def test_unreadable_pdf_falls_back_to_pdf(fake_gemini):
    sent = capture(fake_gemini)
    r = api.post("/api/analyze", files=PDF)  # not a real PDF
    assert r.status_code == 200
    assert not isinstance(sent["contents"][0], str)


def test_resume_input_pdf_forces_pdf(fake_gemini, monkeypatch):
    monkeypatch.setattr(main, "RESUME_INPUT", "pdf")
    sent = capture(fake_gemini)
    r = api.post(
        "/api/analyze", files={"resume": ("r.pdf", make_pdf(RESUME), "application/pdf")}
    )
    assert r.status_code == 200
    assert not isinstance(sent["contents"][0], str)


def test_token_counts_in_header(fake_gemini):
    async def with_usage(**_):
        usage = SimpleNamespace(
            prompt_token_count=900,
            candidates_token_count=700,
            thoughts_token_count=1200,
        )
        return SimpleNamespace(text=json.dumps(GOOD), usage_metadata=usage)

    fake_gemini(with_usage)
    n = len(main.GROUPS)
    assert (
        f'tokens;desc="in={900 * n} out={700 * n} think={1200 * n} calls={n}"'
        in api.post("/api/analyze", files=PDF).headers["server-timing"]
    )


# parallel calls


def test_groups_cover_every_section_exactly_once():
    flat = [k for g in main.GROUPS for k in g]
    assert sorted(flat) == sorted(
        ["ATS", "toneAndStyle", "content", "structure", "skills", "rewrites"]
    )


def test_each_call_asks_only_for_its_group(fake_gemini):
    asked = []

    async def record(config, **_):
        asked.append(sorted(config.response_json_schema["properties"]))
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(record)
    assert api.post("/api/analyze", files=PDF).status_code == 200
    expected = [sorted(["overallScore", *main.GROUPS[0]])] + [
        sorted(g) for g in main.GROUPS[1:]
    ]
    assert sorted(asked) == sorted(expected)


def test_calls_run_in_parallel(fake_gemini):
    """Each call waits for the others to start, so this only passes if they run at the same time."""
    import asyncio

    started, everyone_started = 0, asyncio.Event()

    async def wait_for_others(**_):
        nonlocal started
        started += 1
        if started == len(main.GROUPS):
            everyone_started.set()
        await asyncio.wait_for(everyone_started.wait(), timeout=2)
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(wait_for_others)
    assert api.post("/api/analyze", files=PDF).status_code == 200
    assert started == len(main.GROUPS)


def test_one_group_failing_fails_the_whole_request_clearly(fake_gemini):
    # one group fails: expect a 503, not a half-filled review
    async def structure_busy(config, **_):
        if "structure" in config.response_json_schema["properties"]:
            raise BUSY
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(structure_busy)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 503
    assert "overloaded" in r.json()["detail"]


def test_one_group_bad_json_is_502(fake_gemini):
    async def half_garbage(config, **_):
        if "skills" in config.response_json_schema["properties"]:
            return SimpleNamespace(text="not json")
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(half_garbage)
    assert api.post("/api/analyze", files=PDF).status_code == 502


def test_overall_falls_back_to_average_when_missing(fake_gemini):
    no_overall = {k: v for k, v in GOOD.items() if k != "overallScore"}
    assert main.combine(no_overall).overallScore == 78  # (70 + 80 * 4) / 5


def test_quota_429_falls_back_immediately_without_retry(fake_gemini):
    quota = errors.ClientError(
        429,
        {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}},
    )
    calls = []

    async def primary_out_of_quota(model, **_):
        calls.append(model)
        if model == main.MODELS[0]:
            raise quota
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(primary_out_of_quota)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 200
    assert calls.count(main.MODELS[0]) == len(main.GROUPS)
    assert "retries" not in r.headers["server-timing"]


# cache


class FakeRedis:
    """Minimal stand-in for redis.asyncio."""

    def __init__(self, broken=False):
        self.data, self.ttls, self.broken = {}, {}, broken

    async def get(self, key):
        if self.broken:
            raise ConnectionError("redis down")
        return self.data.get(key)

    async def set(self, key, value, ex=None):
        if self.broken:
            raise ConnectionError("redis down")
        self.data[key], self.ttls[key] = value, ex

    async def incr(self, key):
        if self.broken:
            raise ConnectionError("redis down")
        self.data[key] = self.data.get(key, 0) + 1
        return self.data[key]

    async def expire(self, key, seconds):
        self.ttls[key] = seconds


def counting_gemini(fake_gemini):
    calls = []

    async def generate_content(**_):
        calls.append(1)
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(generate_content)
    return calls


def analyze(job="Software Engineer"):
    return api.post(
        "/api/analyze",
        files={"resume": ("r.pdf", make_pdf(RESUME), "application/pdf")},
        data={"jobTitle": job},
    )


def test_repeat_request_is_served_from_cache(fake_gemini, monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(main, "cache", redis)
    calls = counting_gemini(fake_gemini)

    first = analyze()
    assert (
        first.status_code == 200
        and 'cache;desc="miss"' in first.headers["server-timing"]
    )
    gemini_calls_after_first = len(calls)

    second = analyze()
    assert (
        second.status_code == 200
        and 'cache;desc="hit"' in second.headers["server-timing"]
    )
    assert len(calls) == gemini_calls_after_first
    assert (
        second.json() == first.json()
    )
    assert [t for k, t in redis.ttls.items() if k.startswith("scanly:review:")] == [main.CACHE_TTL]


def test_different_job_is_a_cache_miss(fake_gemini, monkeypatch):
    monkeypatch.setattr(main, "cache", FakeRedis())
    counting_gemini(fake_gemini)
    analyze("Software Engineer")
    assert 'cache;desc="miss"' in analyze("Data Analyst").headers["server-timing"]


def test_redis_down_fails_open(fake_gemini, monkeypatch):
    monkeypatch.setattr(main, "cache", FakeRedis(broken=True))
    counting_gemini(fake_gemini)
    r = analyze()
    assert r.status_code == 200


def test_no_redis_configured_reports_cache_off(fake_gemini):
    counting_gemini(fake_gemini)
    assert 'cache;desc="off"' in analyze().headers["server-timing"]


def test_cache_key_changes_with_version(monkeypatch):
    before = main.cache_key("resume text", "SWE", "")
    monkeypatch.setattr(main, "CACHE_VERSION", main.CACHE_VERSION + "-next")
    assert main.cache_key("resume text", "SWE", "") != before


# error messages


@pytest.mark.parametrize(
    "code, status, message",
    [
        (402, 503, main.UNAVAILABLE),  # prepaid credits depleted
        (401, 503, main.UNAVAILABLE),  # bad API key
        (403, 503, main.UNAVAILABLE),  # permission / project problem
        (400, 422, main.BAD_FILE),  # Gemini couldn't read the input
    ],
)
def test_account_and_input_errors_are_friendly(fake_gemini, code, status, message):
    raw = "Your prepayment credits are depleted. Please go to AI Studio to manage billing."
    err = errors.ClientError(
        code, {"error": {"code": code, "message": raw, "status": "X"}}
    )

    async def fail(**_):
        raise err

    fake_gemini(fail)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == status
    assert r.json()["detail"] == message
    assert (
        "billing" not in r.text and "credits" not in r.text
    )


def test_unexpected_exception_is_friendly(fake_gemini):
    async def boom(**_):
        raise RuntimeError("socket exploded")

    fake_gemini(boom)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 503
    assert r.json()["detail"] == main.UNAVAILABLE


def test_missing_model_404_falls_back_to_next_model(fake_gemini):
    missing = errors.ClientError(404, {"error": {"code": 404, "message": "model not found", "status": "NOT_FOUND"}})
    calls = []

    async def primary_missing(model, **_):
        calls.append(model)
        if model == main.MODELS[0]:
            raise missing
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(primary_missing)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 200
    assert calls.count(main.MODELS[0]) == len(main.GROUPS)  # no retry on 404
    assert f"{main.MODELS[0]}:404" in r.headers["server-timing"]



def test_health_pings_redis(monkeypatch):
    pings = []

    class Pingable(FakeRedis):
        async def ping(self):
            pings.append(1)

    monkeypatch.setattr(main, "cache", Pingable())
    assert api.get("/api/health").json() == {"ok": True}
    assert pings == [1]


def test_health_ok_when_redis_down(monkeypatch):
    class Down(FakeRedis):
        async def ping(self):
            raise ConnectionError("redis down")

    monkeypatch.setattr(main, "cache", Down())
    assert api.get("/api/health").status_code == 200


def test_slow_call_is_hedged_on_same_model(fake_gemini, monkeypatch):
    import asyncio

    monkeypatch.setattr(main, "HEDGE_AFTER", 0.05)
    calls = []

    async def first_call_hangs(model, **_):
        calls.append(model)
        if len(calls) <= len(main.GROUPS):  # every group's first call is slow
            await asyncio.sleep(5)
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(first_call_hangs)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 200
    assert calls == [main.MODELS[0]] * (2 * len(main.GROUPS))
    timing = r.headers["server-timing"]
    assert f'hedged;desc="{len(main.GROUPS)}"' in timing
    assert f'model;desc="{main.MODELS[0]}"' in timing


def test_fast_call_is_not_hedged(fake_gemini):
    calls = []

    async def fast(model, **_):
        calls.append(model)
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(fast)
    r = api.post("/api/analyze", files=PDF)
    assert calls == [main.MODELS[0]] * len(main.GROUPS)
    assert "hedged" not in r.headers["server-timing"]


def test_slow_primary_still_wins_if_backup_fails(fake_gemini, monkeypatch):
    import asyncio

    monkeypatch.setattr(main, "HEDGE_AFTER", 0.05)

    calls = 0

    async def backup_broken(**_):
        nonlocal calls
        calls += 1
        if calls > len(main.GROUPS):  # backups fail on every model
            raise BUSY
        await asyncio.sleep(0.2)
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(backup_broken)
    r = api.post("/api/analyze", files=PDF)
    assert r.status_code == 200
    assert f'model;desc="{main.MODELS[0]}"' in r.headers["server-timing"]


def test_hedged_and_both_fail_is_503(fake_gemini, monkeypatch):
    import asyncio

    monkeypatch.setattr(main, "HEDGE_AFTER", 0.05)

    async def slow_then_busy(**_):
        await asyncio.sleep(0.1)
        raise BUSY

    fake_gemini(slow_then_busy)
    assert api.post("/api/analyze", files=PDF).status_code == 503


# rate limit


def analyze_from(ip, job="Software Engineer"):
    return api.post(
        "/api/analyze",
        files={"resume": ("r.pdf", make_pdf(RESUME), "application/pdf")},
        data={"jobTitle": job},
        headers={"x-forwarded-for": f"{ip}, 10.0.0.1"},
    )


def test_rate_limit_blocks_after_limit(fake_gemini, monkeypatch):
    monkeypatch.setattr(main, "cache", FakeRedis())
    calls = counting_gemini(fake_gemini)
    for i in range(main.RATE_LIMIT):
        assert analyze_from("1.2.3.4", job=f"Job {i}").status_code == 200
    gemini_calls = len(calls)

    r = analyze_from("1.2.3.4", job="One more")
    assert r.status_code == 429
    assert "limit of 10 analyses an hour" in r.json()["detail"]
    assert 0 < int(r.headers["retry-after"]) <= main.RATE_WINDOW
    assert len(calls) == gemini_calls  # blocked before Gemini


def test_rate_limit_is_per_ip(fake_gemini, monkeypatch):
    monkeypatch.setattr(main, "cache", FakeRedis())
    monkeypatch.setattr(main, "RATE_LIMIT", 1)
    counting_gemini(fake_gemini)
    assert analyze_from("1.1.1.1", job="A").status_code == 200
    assert analyze_from("1.1.1.1", job="B").status_code == 429
    assert analyze_from("2.2.2.2", job="C").status_code == 200


def test_cache_hits_are_not_rate_limited(fake_gemini, monkeypatch):
    monkeypatch.setattr(main, "cache", FakeRedis())
    monkeypatch.setattr(main, "RATE_LIMIT", 1)
    counting_gemini(fake_gemini)
    assert analyze_from("1.1.1.1").status_code == 200
    assert analyze_from("1.1.1.1").status_code == 200  # same input, served from cache
    assert analyze_from("1.1.1.1", job="New job").status_code == 429


def test_rate_limit_stores_hashed_ip_with_expiry(fake_gemini, monkeypatch):
    redis = FakeRedis()
    monkeypatch.setattr(main, "cache", redis)
    counting_gemini(fake_gemini)
    analyze_from("9.8.7.6")
    rate_keys = [k for k in redis.data if k.startswith("scanly:rate:")]
    assert len(rate_keys) == 1 and "9.8.7.6" not in rate_keys[0]
    assert redis.ttls[rate_keys[0]] == main.RATE_WINDOW


# scrambled text order (fixtures from eval/parsing.py)

LAYOUTS = Path(__file__).resolve().parent.parent / "eval" / "parsing"


@pytest.mark.parametrize("name", [
    "three-column", "date-column", "icon-sidebar", "header-footer-2-pages",
    "table-layout", "skills-multicolumn", "row-interleaved-columns",
])
def test_ordered_layouts_are_sent_as_text(name):
    assert len(main.extract_text((LAYOUTS / f"{name}.pdf").read_bytes())) >= main.MIN_TEXT_CHARS


def test_scrambled_layout_is_sent_as_pdf(fake_gemini):
    pdf = (LAYOUTS / "absolute-shuffled.pdf").read_bytes()
    assert main.extract_text(pdf) == ""

    sent = []

    async def capture(contents, **_):
        sent.append(contents[0])
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(capture)
    r = api.post("/api/analyze", files={"resume": ("r.pdf", pdf, "application/pdf")})
    assert r.status_code == 200
    assert 'input;desc="pdf"' in r.headers["server-timing"]
    assert all(not isinstance(part, str) for part in sent)  # the PDF itself, not text


def test_single_column_text_is_not_scrambled():
    assert len(main.extract_text(make_pdf("Jane Doe\n" + "Built things that worked well. " * 20))) >= main.MIN_TEXT_CHARS


# bullet rewrites

RESUME = """Jane Doe
Experience
• Worked on the checkout page for the
  web store team.
• Built 3 internal dashboards used by support.
""" + "Other experience and education details. " * 6


def rw(original, rewrite):
    return main.Rewrite(original=original, rewrite=rewrite, why="w")


def test_rewrite_quoting_the_resume_is_kept():
    # the original wraps across two lines in the PDF text
    kept = main.keep_rewrites([rw("Worked on the checkout page for the web store team.",
                                  "Rebuilt the checkout page, raising conversion by [X%].")], RESUME)
    assert len(kept) == 1


def test_rewrite_with_misquoted_original_is_dropped():
    assert main.keep_rewrites([rw("Led a team of 12 engineers.", "Led [N] engineers.")], RESUME) == []


def test_rewrite_adding_a_number_is_dropped():
    made_up = rw("Worked on the checkout page for the web store team.", "Rebuilt checkout, raising conversion 30%.")
    blank = rw("Worked on the checkout page for the web store team.", "Rebuilt checkout, raising conversion [X%].")
    assert main.keep_rewrites([made_up, blank], RESUME) == [blank]


def test_bullet_that_already_has_numbers_is_not_rewritten():
    # in the eval, rewrites of these swapped real results for blanks or changed what the person did
    for rewrite in ("Built [N] dashboards used by support.", "Built 3 dashboards that support uses daily."):
        assert main.keep_rewrites([rw("Built 3 internal dashboards used by support.", rewrite)], RESUME) == []


def test_rewrite_quoting_a_heading_too_is_dropped():
    assert main.keep_rewrites([rw("Experience\nWorked on the checkout page for the web store team.",
                                  "Rebuilt checkout for [N] users.")], RESUME) == []


def test_rewrites_without_resume_text_only_check_numbers():
    # Gemini read the PDF itself, so there's no text to check quotes against
    assert len(main.keep_rewrites([rw("Anything.", "Anything better, by [X%].")], "")) == 1
    assert main.keep_rewrites([rw("Anything.", "Anything better, by 40%.")], "") == []


def test_reviews_saved_before_rewrites_still_load():
    assert main.Feedback.model_validate(GOOD).rewrites == []


def test_analyze_returns_only_checked_rewrites(fake_gemini):
    rewrites = [
        {"original": "Worked on the checkout page for the web store team.", "rewrite": "Rebuilt checkout for [N] users.", "why": "w"},
        {"original": "Invented bullet.", "rewrite": "Invented, better.", "why": "w"},
    ]
    fake_gemini(replies(json.dumps({**GOOD, "rewrites": rewrites})))
    r = api.post("/api/analyze", files={"resume": ("r.pdf", make_pdf(RESUME), "application/pdf")})
    assert r.status_code == 200
    assert [x["original"] for x in r.json()["rewrites"]] == ["Worked on the checkout page for the web store team."]
    assert 'rewrites;desc="1/2"' in r.headers["server-timing"]


def test_only_the_rewrites_call_gets_rewrite_rules(fake_gemini):
    asked = []

    async def record(contents, **_):
        asked.append(contents[1])
        return SimpleNamespace(text=json.dumps(GOOD))

    fake_gemini(record)
    api.post("/api/analyze", files=PDF)
    assert sum('For "rewrites"' in a for a in asked) == 1
