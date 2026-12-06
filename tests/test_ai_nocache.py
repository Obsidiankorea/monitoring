"""GN_AI_NOCACHE=1 — 상황판단 묶음의 시간 기억(자기 호출 30초 · 우려지역 · 판정 60/150초 · 근접 목록 · 보고 120초)을 끈다.
없으면(오늘 배포) 기억은 전과 같다. runtime.json 의 ai_nocache 로 Rust 판에 알린다."""
import json

import pytest
from fastapi.testclient import TestClient

from app import ai, aireport, aiwatch, config, judge, main, snaps


@pytest.fixture(params=[False, True], ids=["cache", "nocache"])
def off(request, monkeypatch):
    if request.param:
        monkeypatch.setenv("GN_AI_NOCACHE", "1")
    else:
        monkeypatch.delenv("GN_AI_NOCACHE", raising=False)
    return request.param


def test_flag_is_exactly_one(monkeypatch):
    for v, want in (("1", True), ("0", False), ("", False), ("true", False), (" 1", False)):
        monkeypatch.setenv("GN_AI_NOCACHE", v)
        assert ai.nocache() is want, v
    monkeypatch.delenv("GN_AI_NOCACHE")
    assert ai.nocache() is False


def test_self_call(off, monkeypatch):
    calls = []

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"n": len(calls)}

    class C:
        def get(self, url, params):
            calls.append((url, params))
            return R()

    monkeypatch.setattr(ai, "_CLIENT", C())
    monkeypatch.setattr(ai, "_GET", {})
    a = ai._get("http://x", "/api/alerts", q=1)
    b = ai._get("http://x", "/api/alerts", q=1)
    assert len(calls) == (2 if off else 1)
    assert (a, b) == (({"n": 1}, {"n": 2}) if off else ({"n": 1}, {"n": 1}))
    assert ai._GET == ({} if off else ai._GET)


def test_lookup(off, monkeypatch, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "인명피해 우려지역.csv").write_text("a\n", "utf-8")
    calls = []
    monkeypatch.setattr(ai, "_lookup_fn", lambda: lambda *a: calls.append(a) or {"sites": [], "n": len(calls)})
    monkeypatch.setattr(ai, "_LK", {})
    for _ in range(2):
        ai._lookup()(tmp_path, "함양시", kind="all")
    assert len(calls) == (2 if off else 1)


def test_judge_situation_and_build(off, monkeypatch):
    sits, builds = [], []
    monkeypatch.setattr(ai, "situation", lambda *a: sits.append(a) or {"n": len(sits)})
    monkeypatch.setattr(judge, "_C", {})
    judge._sit("함양", "http://x", 1.0, "grid")
    judge._sit("함양", "http://x", 1.0, "grid")
    assert len(sits) == (2 if off else 1)
    monkeypatch.setattr(judge, "build", lambda *a: builds.append(a) or {"rows": [], "n": len(builds)})
    monkeypatch.setattr(judge, "_BC", {})
    key = ("all", "http://x", 1.0, 0.0, 0.0, False, None, 0)
    judge._one(key, False)
    judge._one(key, False)
    assert len(builds) == (2 if off else 1)
    judge._one(key, True)                                  # fresh 는 전부터 다시 센다
    assert len(builds) == (3 if off else 2)


def test_watch_snapshot(off, monkeypatch):
    scans = []
    monkeypatch.setattr(aiwatch, "_scan", lambda base: scans.append(base) or {})
    monkeypatch.setattr(aiwatch, "_SNAP", {"t": 0.0, "v": None})
    a = aiwatch.snapshot("http://x")
    b = aiwatch.snapshot("http://x")
    assert len(scans) == (2 if off else 1)
    assert a["n"] == b["n"] == 0


def test_report_ttl(off, monkeypatch):
    calls = []
    monkeypatch.setattr(aireport, "_TTL", {})
    for _ in range(2):
        aireport._cached(("k",), lambda: calls.append(1) or len(calls))
    assert len(calls) == (2 if off else 1)


def test_runtime_json_says(off, tdb, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "STATE", tmp_path)
    monkeypatch.setenv("NO_COLLECT", "1")
    monkeypatch.setattr(main, "SHARED_EVERY", 3600)
    with TestClient(main.app):
        rt = json.loads((tmp_path / "runtime.json").read_text("utf-8"))
    main._RT["on"] = False
    snaps.ON_JOB = None
    assert rt["ai_nocache"] is off and rt["v"] == 1
