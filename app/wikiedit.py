"""위키 고치기 — 상황판단 매뉴얼 칸의 [고치기]. 원본(/wiki)에는 쓰지 않고 요청 파일만 쌓는다.

  · 요청: GN_STATE/wiki_requests/<시각>_<지문8>.json — claude-dev 가 읽기 전용으로 받아(/queue/gn) wiki-queue 가 처리한다.
    원본에 쓰고 git 커밋 · push 하는 곳은 claude-dev 하나(재난상황보고서 jaenan-weather 요청과 같은 줄).
  · 관리자가 보낸 것은 auto=true — wiki-queue auto(1분마다)가 검토 없이 바로 반영한다. 다른 계정은 검토 대기.
  · base = 고치기 시작한 글의 지문. 그 사이 원본이 바뀌었으면 Conflict(지금 글을 돌려준다).
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time

from . import ai, aireport, config

MAX = 3 * 1024 * 1024
_LOCK = threading.Lock()


class Conflict(Exception):
    def __init__(self, cur: dict):
        super().__init__("그 사이 다른 곳에서 고쳤다")
        self.cur = cur


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def req_dir():
    return config.STATE / "wiki_requests"


def src(name: str) -> dict:
    """글 하나 — 머리말까지 통째로(고치기 칸에 넣는다). 이름은 위키 목록에 있는 것만(경로를 받지 않는다)."""
    p = aireport._index().get(name)
    if not p:
        raise LookupError(f"위키에 없는 문서: {name}")
    b = p.read_bytes()
    return {"name": name, "path": p.relative_to(ai.wiki()).as_posix(), "text": b.decode("utf-8", "replace").replace("\r\n", "\n"), "sha": _sha(b)}


def note(name: str, base: str, text: str, who: str, admin: bool) -> dict:
    text = str(text or "").replace("\r\n", "\n")
    data = text.encode("utf-8")
    if not data.strip():
        raise ValueError("빈 글은 저장하지 않는다")
    if len(data) > MAX:
        raise ValueError("글이 너무 크다(3MB 까지)")
    with _LOCK:
        cur = src(name)
        if cur["text"] == text:
            return {"same": True, "path": cur["path"]}
        if cur["sha"] != base:
            raise Conflict(cur)
        d = req_dir()
        d.mkdir(parents=True, exist_ok=True)
        os.chmod(d, 0o755)                            # claude-dev(uid 10000)가 읽기 전용으로 읽는다
        new = _sha(data)
        fn = f"{time.strftime('%Y%m%d%H%M%S')}_{new[:8]}.json"
        tmp = d / f".{fn}.tmp"
        tmp.write_text(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "path": cur["path"], "base": base, "sha": new,
                                   "new": False, "who": who[:20], "from": "경남기상재난", "auto": bool(admin), "text": text},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, d / fn)
    return {"same": False, "queued": True, "auto": bool(admin), "path": cur["path"], "sha": new}
