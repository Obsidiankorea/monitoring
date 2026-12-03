"""state/ 를 읽기 전용으로 붙인 Rust 판이 DB 를 열 수 있게 -wal · -shm 이 남아 있어야 한다."""
import sqlite3

from app import db


def _side(p):
    return [p.with_name(p.name + s).exists() for s in ("-wal", "-shm")]


def test_keeper_leaves_wal_files(tmp_path, monkeypatch):
    p = tmp_path / "t.db"
    monkeypatch.setattr(db, "DB_PATH", p)
    db.init()
    assert _side(p) == [False, False]            # 붙들지 않으면 닫을 때 지워진다
    db.keep_wal()
    try:
        db.log_collect("x", True, "2026-01-01 00:00")
        assert _side(p) == [True, True]
        ro = sqlite3.connect(f"file:{p}?mode=ro", uri=True)
        assert ro.execute("SELECT COUNT(*) FROM collect_log").fetchone()[0] == 1
        ro.close()
        # 붙든 연결이 트랜잭션을 남기지 않아 체크포인트가 끝까지 돈다
        with db.tx() as con:
            assert con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    finally:
        db.release_wal()
    assert _side(p) == [False, False]
