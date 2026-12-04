"""키 지우기 — httpx 오류 글의 인코딩된 키까지."""
import httpx

from app import keymask

KEY = "ab+cd/ef=="   # 가짜 키(공공데이터포털 키 모양)


def _err(url, **params):
    r = httpx.Client().build_request("GET", url, params=params)
    return str(httpx.HTTPStatusError("x", request=r, response=httpx.Response(403, request=r))) + f" for url '{r.url}'"


def test_hides_encoded_query_key():
    t = keymask.hide(_err("http://127.0.0.1/a", serviceKey=KEY, pageNo=1), KEY)
    assert "ab" not in t.split("?")[1] and "pageNo=1" in t


def test_hides_raw_and_encoded_in_path():
    t = keymask.hide(f"/x/{KEY}/y /x/ab%2Bcd%2Fef%3D%3D/y /x/ab%2bcd%2fef%3d%3d/y", KEY)
    assert t == "/x/***/y /x/***/y /x/***/y"


def test_empty_key_keeps_text():
    assert keymask.hide("시간 초과", "") == "시간 초과"


def test_mask_before_cut():
    t = keymask.hide("e" * 150 + " " + KEY, KEY)[:160]
    assert "ab+" not in t
