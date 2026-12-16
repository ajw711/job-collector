"""Lever 채용 게시판 수집기.

공개 API `api.lever.co/v0/postings/{slug}?mode=json` 한 번으로 회사의 전체 공고를 받는다.
경력 조건은 '자격요건' 같은 목록(lists)에서만 연차를 뽑고, 본문은 저장하지 않는다.
"""
from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from collector.ats_common import SourceError, employment_label, get_json
from collector.experience import html_to_text, infer_careers
from collector.models import Job, is_korea, uniq

API = "https://api.lever.co/v0/postings/{slug}?mode=json"
REQ_LIST = re.compile(r"자격|경력|역량|필요한|이런\s*분|requirement|qualification|what\s*you|必要|応募資格", re.I)
NOT_REQ = re.compile(r"우대|더\s*좋|preferred|nice|bonus|歓迎", re.I)


def normalize(p: dict, slug: str, company: str) -> Job:
    cat = p.get("categories") or {}
    title = (p.get("text") or "").strip()
    locations = uniq((cat.get("allLocations") or []) + [cat.get("location")])
    req = "\n".join(
        html_to_text(l.get("content") or "")
        for l in p.get("lists") or []
        if REQ_LIST.search(l.get("text") or "") and not NOT_REQ.search(l.get("text") or "")
    )
    created = p.get("createdAt")
    open_date = datetime.fromtimestamp(created / 1000, ZoneInfo("Asia/Seoul")).date().isoformat() if created else ""
    country = p.get("country") or ""
    return Job(
        source="lever",
        site=f"https://jobs.lever.co/{slug}",
        company=company,
        external_id=str(p["id"]),
        title=title,
        url=p.get("hostedUrl") or "",
        fields=uniq([cat.get("department")]),
        occupations=uniq([cat.get("team")]),
        careers=infer_careers(title, req),
        employments=uniq([employment_label(cat.get("commitment") or "")]),
        locations=locations,
        remote=(p.get("workplaceType") or "") == "remote",
        open_date=open_date,
        korea=country == "KR" if country else is_korea(locations),
    )


def collect(slug: str, company: str, fetcher) -> list[Job]:
    data = get_json(fetcher, API.format(slug=slug))
    if not isinstance(data, list):
        raise SourceError("공고 목록이 아님")
    return [normalize(p, slug, company) for p in data if p.get("id")]
