"""나인하이어(Ninehire) 채용 사이트 수집기.

나인하이어 채용 사이트(`{회사}.ninehire.site` 또는 회사 전용 도메인)는
- 목록 페이지의 `__NEXT_DATA__`에 공고 목록 '첫 페이지'(10~25건)를 구조화된 값으로 담고,
- sitemap.xml에 진행 중 공고 주소(`/job_posting/{addressKey}`)를 전부 싣는다.
- 공고 상세 페이지의 `__NEXT_DATA__`에는 그 공고 하나의 같은 값이 있다.

robots.txt는 `/api/`와 `?page=` 같은 목록 넘기기를 막는다. 그래서 다음 순서로 모은다.
  1) sitemap에서 공고 주소 전체 → 2) 목록 페이지 첫 페이지로 채움 → 3) 남은 공고만 상세 페이지를 하나씩.
공고 본문(jobPosting.content)은 기술 태그만 뽑고 저장하지 않는다.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from collector.models import Job, is_korea, job_from_record, uniq
from collector.skills import extract as extract_skills

NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)
POSTING_KEY = re.compile(r"/job_posting/([A-Za-z0-9]+)")
DETAIL_DELAY = 1.0
RETRY_WAITS = (5, 10)
RETRY_STATUS = {403, 429, 500, 502, 503, 504}

EMPLOYMENT_LABELS = {
    "full_time": "정규직",
    "contractor": "계약직",
    "intern": "인턴",
    "freelancer": "프리랜서",
    "part_time": "파트타임",
}


class NinehireError(Exception):
    """나인하이어 사이트를 읽지 못함."""


def _props(html: str) -> dict:
    m = NEXT_DATA.search(html or "")
    if not m:
        raise NinehireError("__NEXT_DATA__ 없음")
    try:
        return json.loads(m.group(1))["props"]["pageProps"]
    except (KeyError, TypeError, ValueError) as e:
        raise NinehireError(f"구조가 다름: {e!r}") from e


def posting_keys(sitemap_xml: str) -> list[str]:
    return uniq(POSTING_KEY.findall(sitemap_xml or ""))


def list_page_postings(html: str) -> tuple[list[dict], int]:
    """목록 페이지에 실린 공고들과, 그 목록이 말하는 전체 개수."""
    fallback = _props(html).get("jobPostingsFallback") or {}
    postings: list[dict] = []
    total = 0
    for v in fallback.values():
        if not isinstance(v, dict):
            continue
        postings += [r for r in v.get("results") or [] if isinstance(r, dict)]
        total = max(total, int(v.get("count") or 0))
    return postings, total


def detail_posting(html: str) -> dict | None:
    """상세 페이지의 공고 정보. 본문(jobPosting.content)은 기술 태그만 뽑아 붙이고 버린다."""
    props = _props(html)
    rec = props.get("recruitment")
    if not isinstance(rec, dict):
        return None
    body = (props.get("jobPosting") or {}).get("content") if isinstance(props.get("jobPosting"), dict) else None
    if body:
        rec = rec | dict(zip(("skills", "skills_pref"), extract_skills(body)))
    return rec


def skills_from_detail(html: str) -> tuple[list[str], list[str]] | None:
    rec = detail_posting(html)
    if not rec or "skills" not in rec:
        return None
    return rec["skills"], rec["skills_pref"]


def is_open(rec: dict) -> bool:
    return rec.get("status") == "in_progress" and rec.get("jobPostingIsActive") is not False and rec.get("isListExposed") is not False


def career_label(c: dict | None) -> str:
    if not c or not c.get("type"):
        return ""
    t = c["type"]
    if t == "newcomer":
        return "신입"
    if t == "irrelevant":
        return "경력무관"
    if t == "experienced":
        r = c.get("range") or {}
        lo, hi = r.get("over") or 0, r.get("below") or 0
        if lo and hi:
            return f"경력 {lo}~{hi}년"
        if lo:
            return f"경력 {lo}년+"
        if hi:
            return f"경력 ~{hi}년"
        return "경력"
    return t


def kst_date(ts: str | None) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Seoul")).date().isoformat()
    except ValueError:
        return ts[:10]


def normalize(rec: dict, site: str, company: str) -> Job:
    places = rec.get("jobLocations") or []
    locations = uniq(p.get("placeName") or p.get("addressName") for p in places)
    addresses = [f"{p.get('placeName') or ''} {p.get('addressName') or ''}".strip() for p in places]
    return Job(
        source="ninehire",
        site=site,
        company=company,
        external_id=str(rec.get("recruitmentId") or rec["addressKey"]),
        title=(rec.get("externalTitle") or rec.get("title") or "").strip(),
        url=f"{site}/job_posting/{rec['addressKey']}",
        fields=uniq([(rec.get("jobGroup") or {}).get("title")]),
        occupations=uniq([(rec.get("jobTask") or {}).get("title")]),
        careers=uniq([career_label(rec.get("career"))]),
        employments=uniq(EMPLOYMENT_LABELS.get(e, e) for e in rec.get("employmentType") or []),
        locations=locations,
        division=((rec.get("affiliation") or {}).get("title") or ""),
        open_date=kst_date(rec.get("createdAt")),
        # 마감일은 '날짜 지정' 공고만 의미가 있다 (상시·채용 시 마감 공고의 endAt은 내부 값)
        due_date=kst_date(rec.get("endAt")) if rec.get("deadlineType") == "custom_deadline" else "",
        korea=is_korea(addresses),
        skills=rec.get("skills"),
        skills_pref=rec.get("skills_pref"),
    )


def _get(fetcher, url: str):
    page = fetcher.get(url)
    for wait in RETRY_WAITS:
        if page.ok or page.error == "robots" or (page.status and page.status not in RETRY_STATUS):
            break
        time.sleep(wait)
        page = fetcher.get(url)
    return page


def collect(site: str, company: str, fetcher, list_path: str = "/",
            known: dict[str, dict] | None = None) -> tuple[list[Job], dict]:
    """사이트 한 곳의 진행 중 공고를 모두 가져온다. (공고, 메모)

    known(공고 주소 → 지난 기록)에 있는 공고는 상세 페이지를 다시 읽지 않고 지난 기록을 쓴다.
    """
    sm = _get(fetcher, f"{site}/sitemap.xml")
    if sm.error == "robots":
        raise NinehireError("robots.txt가 sitemap을 막음")
    keys = posting_keys(sm.html) if sm.ok else []

    page = _get(fetcher, site + list_path)
    if page.error == "robots":
        raise NinehireError("robots.txt가 목록 페이지를 막음")
    if not page.ok:
        raise NinehireError(f"목록 페이지 접속 실패({page.status or page.error})")
    listed, total = list_page_postings(page.html)

    by_key = {r["addressKey"]: r for r in listed if r.get("addressKey")}
    reused: list[Job] = []
    for key in keys:
        if key in by_key:
            continue
        if known and (old := known.get(f"{site}/job_posting/{key}")):
            reused.append(job_from_record(old))
            continue
        detail = _get(fetcher, f"{site}/job_posting/{key}")
        if detail.status == 404:
            continue  # sitemap에는 남았지만 내려간 공고
        if not detail.ok:
            # 일부만 읽고 나머지를 마감 처리하지 않도록 사이트 전체를 실패로 본다
            raise NinehireError(f"공고 {key} 접속 실패({detail.status or detail.error})")
        rec = detail_posting(detail.html)
        if rec and rec.get("addressKey"):
            by_key[key] = rec
        time.sleep(DETAIL_DELAY)

    jobs = [normalize(r, site, company) for r in by_key.values() if is_open(r)] + reused
    if not keys and total > len(listed):
        raise NinehireError(f"sitemap이 비어 있고 목록은 {total}건 중 {len(listed)}건만 보임")
    return jobs, {"listed_total": total, "sitemap": len(keys)}
