"""그리팅(Greeting) 채용 사이트 수집기.

그리팅 채용 사이트(`{회사}.career.greetinghr.com` 또는 회사 전용 도메인)는
페이지 HTML 안의 `__NEXT_DATA__` JSON에 그 회사의 '진행 중 공고 전체 목록'을 담아 보낸다.
그래서 회사당 페이지 1번만 열면 모든 공고를 구조화된 값(직군, 경력, 근무지 …)으로 얻는다.

robots.txt: 일반 봇은 허용(`Content-Signal: search=yes, ai-train=no`).
→ 검색용 색인(제목·조건·원문 링크)만 만들고, 공고 본문은 복사하지 않는다.
"""
from __future__ import annotations

import json
import re
import time
from collector.models import Job, is_korea, job_from_record, uniq as _uniq
from collector.skills import extract as extract_skills

ROOT_PATHS = ("/", "/ko/home", "/ko", "/ko/career", "/ko/intro")
DETAIL_DELAY = 1.0  # 상세 페이지를 여러 장 읽을 때 사이 간격(초)
RETRY_WAITS = (5, 10)  # 일시적 거절(403·429·5xx) 때 천천히 다시 시도
RETRY_STATUS = {403, 429, 500, 502, 503, 504}
NEXT_DATA = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)

CAREER_LABELS = {
    "NEW": "신입",
    "NEWCOMER": "신입",
    "NEW_COMER": "신입",
    "EXPERIENCED": "경력",
    "NOT_MATTER": "경력무관",
}
EMPLOYMENT_LABELS = {
    "FULL_TIME_WORKER": "정규직",
    "CONTRACT_WORKER": "계약직",
    "INTERN_WORKER": "인턴",
    "PART_TIME_WORKER": "파트타임",
    "FREELANCER": "프리랜서",
}


class NotGreetingSite(Exception):
    """그리팅 사이트가 아니거나 구조가 바뀌어 공고 목록을 못 찾음."""




def career_label(c: dict | None) -> str:
    if not c:
        return ""
    ctype = c.get("careerType") or ""
    label = CAREER_LABELS.get(ctype, ctype)
    lo, hi = c.get("careerFrom"), c.get("careerTo")
    if ctype == "EXPERIENCED" and (lo or hi):
        if lo and hi:
            label += f" {lo}~{hi}년"
        elif lo:
            label += f" {lo}년+"
        else:
            label += f" ~{hi}년"
    return label


def parse_page(html: str) -> tuple[str, list[dict]]:
    """페이지에서 (워크스페이스 이름, 원본 공고 목록)을 꺼낸다."""
    m = NEXT_DATA.search(html)
    if not m:
        raise NotGreetingSite("__NEXT_DATA__ 없음")
    try:
        props = json.loads(m.group(1))["props"]["pageProps"]
        queries = props["dehydratedState"]["queries"]
    except (KeyError, TypeError, ValueError) as e:
        raise NotGreetingSite(f"구조가 다름: {e!r}") from e

    openings = None
    for q in queries:
        if q.get("queryKey") == ["openings"]:
            state = q.get("state") or {}
            if state.get("status") != "success":
                raise NotGreetingSite(f"공고 목록 상태: {state.get('status')}")
            openings = state.get("data") or []
    if openings is None:
        raise NotGreetingSite("openings 쿼리 없음")
    workspace = ((props.get("careerBaseInfo") or {}).get("workspace") or {}).get("name", "")
    return workspace, openings


def normalize(opening: dict, site: str, company: str) -> Job:
    positions = ((opening.get("openingJobPosition") or {}).get("openingJobPositions")) or []
    places = [p.get("workspacePlace") or {} for p in positions]
    oid = str(opening["openingId"])
    locations = _uniq(pl.get("location") or pl.get("place") for pl in places)
    return Job(
        source="greeting",
        site=site,
        company=company,
        external_id=oid,
        title=(opening.get("title") or "").strip(),
        url=f"{site}/o/{oid}",
        fields=_uniq((p.get("workspaceField") or {}).get("field") for p in positions),
        occupations=_uniq(
            (p.get("workspaceOccupation") or {}).get("occupation") or (p.get("workspaceJob") or {}).get("job")
            for p in positions
        ),
        careers=_uniq(career_label(p.get("jobPositionCareer")) for p in positions),
        employments=_uniq(
            EMPLOYMENT_LABELS.get(t, t)
            for t in ((p.get("jobPositionEmployment") or {}).get("employmentType") for p in positions)
        ),
        locations=locations,
        remote=any(pl.get("workFromHome") for pl in places),
        division=(opening.get("workspaceDivision") or {}).get("division") or "",
        open_date=(opening.get("openDate") or "")[:10],
        due_date=(opening.get("dueDate") or "")[:10],
        korea=is_korea(locations),
        skills=opening.get("skills"),
        skills_pref=opening.get("skills_pref"),
    )


def _next_data(html: str) -> dict:
    m = NEXT_DATA.search(html)
    if not m:
        raise NotGreetingSite("__NEXT_DATA__ 없음")
    try:
        return json.loads(m.group(1))["props"]["pageProps"]
    except (KeyError, TypeError, ValueError) as e:
        raise NotGreetingSite(f"구조가 다름: {e!r}") from e


def parse_opening_page(html: str) -> dict | None:
    """공고 상세 페이지(/o/{id})에서 공고 하나를 목록과 같은 모양으로 꺼낸다. 마감된 공고면 None."""
    props = _next_data(html)
    for q in (props.get("dehydratedState") or {}).get("queries") or []:
        key = q.get("queryKey") or []
        if len(key) > 1 and key[1] == "getOpeningById":
            data = ((q.get("state") or {}).get("data") or {}).get("data") or {}
            info = data.get("openingsInfo") or {}
            if not info.get("openingId") or info.get("status") not in (None, "OPEN"):
                return None
            positions = (data.get("jobPositionSetting") or {}).get("jobPositions") or []
            opening = {k: v for k, v in info.items() if k != "detail"}  # 본문은 버린다 (기술 태그만 남김)
            opening["skills"], opening["skills_pref"] = extract_skills(info.get("detail") or "")
            opening["openingJobPosition"] = {"openingJobPositions": positions}
            return opening
    raise NotGreetingSite("getOpeningById 없음")


def skills_from_detail(html: str) -> tuple[list[str], list[str]] | None:
    """상세 페이지에서 기술 태그만. 공고가 없거나 마감됐으면 None."""
    opening = parse_opening_page(html)
    return (opening["skills"], opening["skills_pref"]) if opening else None


def opening_ids_in(html: str, site: str) -> list[str]:
    """회사 자체 채용 페이지에 걸린 그리팅 공고 링크에서 공고 번호를 모은다."""
    host = re.escape(site.split("://", 1)[-1])
    return _uniq(re.findall(rf"https?://{host}/(?:[a-z]{{2}}/)?o/(\d+)", html))


def collect_via_list_page(site: str, company: str, list_page: str, fetcher, known: dict[str, dict] | None = None) -> list[Job]:
    """그리팅 첫 화면이 닫혀 있고 공고 목록이 회사 자체 사이트에 있는 경우 (예: 오늘의집).

    목록 페이지에서 공고 번호를 모은 뒤, 처음 보는 공고만 상세 페이지를 하나씩 읽는다.
    known(공고 주소 → 지난 기록)에 있는 공고는 지난 기록을 그대로 쓴다 (같은 페이지를 매일 다시 읽지 않도록).
    상세 페이지 하나라도 못 읽으면 사이트 전체를 실패로 본다 (일부만 읽고 나머지를 마감 처리하지 않도록).
    """
    page = fetcher.get(list_page)
    if page.error == "robots":
        raise NotGreetingSite("목록 페이지 robots.txt가 수집을 막음")
    if not page.ok:
        raise NotGreetingSite(f"목록 페이지 접속 실패({page.status or page.error})")
    ids = opening_ids_in(page.html, site)
    if not ids:
        raise NotGreetingSite("목록 페이지에 그리팅 공고 링크 없음")
    jobs = []
    for oid in ids:
        if known and (rec := known.get(f"{site}/o/{oid}")):
            jobs.append(job_from_record(rec))
            continue
        detail = fetcher.get(f"{site}/ko/o/{oid}")
        for wait in RETRY_WAITS:
            if detail.ok or detail.error == "robots" or (detail.status and detail.status not in RETRY_STATUS):
                break
            time.sleep(wait)
            detail = fetcher.get(f"{site}/ko/o/{oid}")
        if detail.status == 404:
            continue  # 목록에는 남았지만 이미 내려간 공고
        if not detail.ok:
            raise NotGreetingSite(f"공고 {oid} 접속 실패({detail.status or detail.error})")
        opening = parse_opening_page(detail.html)
        if opening:
            jobs.append(normalize(opening, site, company))
        time.sleep(DETAIL_DELAY)
    return jobs


def collect(site: str, company: str, fetcher, list_page: str | None = None,
            known: dict[str, dict] | None = None) -> tuple[list[Job], str]:
    """사이트 한 곳의 공고를 모두 가져온다. (공고 목록, 워크스페이스 이름)"""
    if list_page:
        return collect_via_list_page(site, company, list_page, fetcher, known), ""
    # 첫 화면 주소가 회사마다 달라서 (/, /ko/home, …) 공고 목록이 나올 때까지 몇 개 시도한다.
    last_error = ""
    for path in ROOT_PATHS:
        page = fetcher.get(site + path)
        if page.error == "robots":
            raise NotGreetingSite("robots.txt가 수집을 막음")
        if not page.ok:
            last_error = f"접속 실패({page.status or page.error})"
            continue
        try:
            workspace, openings = parse_page(page.html)
            break
        except NotGreetingSite as e:
            last_error = str(e)
    else:
        raise NotGreetingSite(last_error)
    jobs = [normalize(o, site, company) for o in openings if o.get("openingId") is not None]
    return jobs, workspace
