"""오류 글에서 키 지우기. httpx 오류에는 주소가 통째로 실려, 키가 URL 인코딩된 모양(%2B · %2F · %3D)으로도 나온다."""
import re
from urllib.parse import quote, quote_plus

_PARAM = re.compile(r"((?:serviceKey|apiKey|authKey)=)[^&\s'\"]+", re.I)


def hide(text: object, key: str) -> str:
    """키(그대로 · 인코딩)와 키 자리 질의값을 ***. ⚠️ 글을 자르기 **전에** 부른다 — 먼저 자르면 키 앞토막이 남는다."""
    t = _PARAM.sub(r"\1***", str(text))
    for v in sorted({key, quote(key, safe=""), quote(key), quote_plus(key)} if key else set(), key=len, reverse=True):
        t = re.sub(re.escape(v), "***", t, flags=re.I) if "%" in v else t.replace(v, "***")
    return t
