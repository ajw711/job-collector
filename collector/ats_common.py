"""Greenhouse·Lever 공통 도우미."""
from __future__ import annotations

import json
import re


class SourceError(Exception):
    """API에서 공고 목록을 못 받음."""


API_MAX_BYTES = 50_000_000  # 쿠팡처럼 공고가 수백 건이면 본문 포함 응답이 수 MB


def get_json(fetcher, url: str):
    page = fetcher.get(url, max_bytes=API_MAX_BYTES)
    if page.error == "robots":
        raise SourceError("robots.txt가 수집을 막음")
    if not page.ok or not page.html:
        raise SourceError(f"접속 실패({page.status or page.error})")
    try:
        return json.loads(page.html)
    except ValueError as e:
        raise SourceError(f"JSON 아님: {e}") from e


def employment_label(text: str) -> str:
    t = text or ""
    if re.search(r"인턴|intern|インターン", t, re.I):
        return "인턴"
    if re.search(r"계약|기간제|契約|contract|temporary|fixed[\s-]*term", t, re.I):
        return "계약직"
    if re.search(r"파트|part[\s-]*time", t, re.I):
        return "파트타임"
    if re.search(r"정규|正社員|full[\s-]*time|regular|permanent", t, re.I):
        return "정규직"
    return t.strip()
