"""Rust 판(gn-monitor-rs)과 같이 볼 때 — SKIP_COLLECT 로 주기 일 끄기 · state/runtime.json · DB 설정 다시 읽기.
이름이 없으면(오늘 배포) 스케줄 · 답이 예전과 같아야 한다."""
import json

from fastapi.testclient import TestClient

from app import aiwatch, config, main, snaps

COLLECT = ",".join(main.COLLECTORS)                       # 수집기는 시험에서 늘 끈다(망에 나가지 않게)
JOBS = {"aiwatch", "judgewarm", "reportwait", "lawwatch", "rhwpwatch", "river", "safety", "sansatai", "its", "maint"}


def _jobs(monkeypatch, tmp_path, skip: str) -> set:
    monkeypatch.setattr(config, "STATE", tmp_path)
    monkeypatch.delenv("NO_COLLECT", raising=False)
    monkeypatch.setenv("SKIP_COLLECT", skip)
    monkeypatch.setattr(main, "SHARED_EVERY", 3600)
    with TestClient(main.app):
        ids = {j.id for j in main.app.state.sched.get_jobs()}
        rt = json.loads((tmp_path / "runtime.json").read_text("utf-8"))
    main._RT["on"] = False
    snaps.ON_JOB = None
    return ids, rt


def test_skip_names_every_job(tdb, monkeypatch, tmp_path):
    ids, rt = _jobs(monkeypatch, tmp_path, COLLECT)
    assert ids == JOBS                                     # 수집기만 끄면 주기 일은 그대로(오늘과 같다)
    assert rt["collecting"] is True and rt["reports_busy"] == 0 and rt["snaps_job"] is None and rt["v"] == 1
    for name in JOBS:
        ids, _ = _jobs(monkeypatch, tmp_path, f"{COLLECT},{name}")
        assert ids == JOBS - {name}, name
    ids, _ = _jobs(monkeypatch, tmp_path, f"{COLLECT}, maint ,its,reportwait")
    assert ids == JOBS - {"maint", "its", "reportwait"}


def test_wait_post_skips_immediate_tick(tdb, monkeypatch):
    from app import reports
    ran = []
    monkeypatch.setattr(reports, "wait_set", lambda *a, **k: {"x": 1})
    monkeypatch.setattr(reports, "wait_tick", lambda *a, **k: ran.append(1))
    c = TestClient(main.app)
    monkeypatch.setenv("SKIP_COLLECT", "bangjae,reportwait")
    assert c.post("/api/reports/wait", json={"id": "x"}).json() == {"wait": {"x": 1}}
    monkeypatch.setenv("SKIP_COLLECT", "bangjae")
    assert c.post("/api/reports/wait", json={"id": "x"}).json() == {"wait": {"x": 1}}
    import time
    for _ in range(100):
        if ran:
            break
        time.sleep(0.02)
    assert ran == [1]                                      # 끄지 않았을 때만 곧바로 한 바퀴


def test_river_first_request_and_slide_skip(tdb, monkeypatch):
    from app import river, safety
    calls = []

    async def fake(name):
        calls.append(name)
    monkeypatch.setattr(river, "run", lambda: fake("river"))
    monkeypatch.setattr(safety, "run", lambda: fake("safety"))
    monkeypatch.setattr(river, "status", lambda: {"on": True, "rows": []})
    monkeypatch.setattr(river, "_LIVE", {**river._LIVE, "at": None})
    monkeypatch.setattr(safety, "slide_why", lambda: "호우")
    monkeypatch.setattr(safety, "status", lambda: {"ok": 1})
    c = TestClient(main.app)
    monkeypatch.setenv("SKIP_COLLECT", "river,safety")
    c.get("/api/river")
    assert c.put("/api/settings/slide", json={"mode": "on"}).json() == {"ok": 1}
    assert calls == []
    monkeypatch.setenv("SKIP_COLLECT", "")
    c.get("/api/river")
    c.put("/api/settings/slide", json={"mode": "auto"})
    assert calls == ["river", "safety"]


def test_runtime_file(tdb, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "STATE", tmp_path)
    main.runtime_write()
    assert not (tmp_path / "runtime.json").exists()       # 서버로 뜨지 않았으면(import · 시험) 쓰지 않는다
    monkeypatch.setitem(main._RT, "on", True)
    monkeypatch.setitem(main.REP_BUSY, "n", 2)
    monkeypatch.setattr(snaps, "JOB", {"name": "snap-x", "done": False, "error": None, "meta": None, "started": "10:00:00"})
    main.runtime_write()
    d = json.loads((tmp_path / "runtime.json").read_text("utf-8"))
    assert d["reports_busy"] == 2 and d["snaps_job"]["name"] == "snap-x" and d["collecting"] is False
    assert d["state"] == str(tmp_path) and abs(d["at"] - __import__("time").time()) < 5
    monkeypatch.setattr(snaps, "JOB", {"name": "x", "meta": {1, 2}})   # JSON 으로 못 쓰는 값
    main.runtime_write()
    d = json.loads((tmp_path / "runtime.json").read_text("utf-8"))
    assert d["snaps_job"] is None and d["snaps_job_unknown"] is True
    assert not [p.name for p in tmp_path.iterdir() if p.name.startswith(".runtime")]   # 임시 파일이 남지 않는다


def test_sync_settings_resets_caches_when_db_changes(tdb, monkeypatch):
    from app import ai, aireport
    hits = []
    monkeypatch.setattr(aireport, "reset_cache", lambda: hits.append("report"))
    monkeypatch.setattr(ai, "reset_wiki_cache", lambda: hits.append("wiki"))
    monkeypatch.setattr(main, "_SEEN", {})
    assert main.sync_settings() == [] and hits == []       # 처음은 기억만
    aiwatch._SNAP["v"] = {"x": 1}
    tdb.put_setting("sigun_stage_over", {"도": {"stage": "비상1단계", "at": "202612061200"}})
    assert main.sync_settings() == ["sigun_stage_over"] and hits == ["report"] and aiwatch._SNAP["v"] is None
    assert main.sync_settings() == [] and hits == ["report"]
    tdb.put_setting("ai_wiki", "/x")
    assert main.sync_settings() == ["ai_wiki"] and hits == ["report", "wiki"]
    tdb.put_setting("ai_wiki", "/y")
    main.settings_seen()                                   # 이 프로세스가 쓴 것 — 다시 비우지 않는다
    assert main.sync_settings() == [] and hits == ["report", "wiki"]


def test_sync_settings_reschedules_on_interval_change(tdb, monkeypatch):
    seen = []

    class Job:
        def __init__(self, k):
            self.k = k

        def reschedule(self, trigger, seconds):
            seen.append((self.k, seconds))

    class Sched:
        def get_job(self, k):
            return Job(k) if k == "rain" else None
    monkeypatch.setattr(main.app.state, "sched", Sched(), raising=False)
    monkeypatch.setitem(main._APPLIED, "v", main.intervals())
    assert main.sync_settings() == [] and seen == []
    tdb.put_setting("intervals", {"rain": 900})
    assert main.sync_settings()[:1] == ["intervals"] and seen == [("rain", 900)]
    assert main.sync_settings() == [] and seen == [("rain", 900)]
    tdb.put_setting("api_saver", {"on": True, "min": 20})
    main.sync_settings()
    assert seen[-1] == ("rain", 1200)
