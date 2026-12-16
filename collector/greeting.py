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
from dataclasses import dataclass, field

ROOT_PATHS = ("/", "/ko/home", "/ko", "/ko/career", "/ko/intro")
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


@dataclass
class Job:
    source: str
    site: str  # 채용 사이트 기준 주소 (예: https://kurly.career.greetinghr.com)
    company: str
    external_id: str
    title: str
    url: str
    fields: list[str] = field(default_factory=list)  # 직군 (테크, 마케팅 …)
    occupations: list[str] = field(default_factory=list)  # 직무 (백엔드, MD …)
    careers: list[str] = field(default_factory=list)  # 신입 / 경력 3년+ / 경력무관
    employments: list[str] = field(default_factory=list)  # 정규직 / 계약직 / 인턴
    locations: list[str] = field(default_factory=list)
    remote: bool = False
    division: str = ""
    open_date: str = ""
    due_date: str = ""  # 비어 있으면 상시채용 또는 채용 시 마감

    @property
    def key(self) -> str:
        return f"{self.source}:{self.site}:{self.external_id}"


def _uniq(values) -> list[str]:
    out: list[str] = []
    for v in values:
        if v and v not in out:
            out.append(v)
    return out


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
        locations=_uniq(pl.get("location") or pl.get("place") for pl in places),
        remote=any(pl.get("workFromHome") for pl in places),
        division=(opening.get("workspaceDivision") or {}).get("division") or "",
        open_date=(opening.get("openDate") or "")[:10],
        due_date=(opening.get("dueDate") or "")[:10],
    )


def collect(site: str, company: str, fetcher) -> tuple[list[Job], str]:
    """사이트 한 곳의 공고를 모두 가져온다. (공고 목록, 워크스페이스 이름)"""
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
