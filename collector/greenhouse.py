"""Greenhouse 채용 게시판 수집기.

공개 API `boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true` 한 번으로 회사의 전체 공고를 받는다.
경력 조건은 구조화돼 있지 않아 본문의 '자격 요건' 구역에서 연차를, 본문 전체에서 기술 태그를 뽑고, 본문은 저장하지 않는다.
쿠팡처럼 해외 법인 공고가 섞인 곳이 있어 근무지로 국내 여부(korea)를 표시한다.
"""
from __future__ import annotations

from collector.ats_common import SourceError, employment_label, get_json
from collector.experience import html_to_text, infer_careers, requirement_section
from collector.models import Job, is_korea, uniq
from collector.skills import extract as extract_skills

API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true"
REMOTE_WORDS = ("remote", "재택", "원격")


def _meta(job: dict) -> dict[str, str]:
    out = {}
    for m in job.get("metadata") or []:
        v = m.get("value")
        if isinstance(v, list):
            v = ", ".join(map(str, v))
        if v:
            out[m.get("name") or ""] = str(v)
    return out


def normalize(job: dict, token: str, company: str) -> Job:
    title = (job.get("title") or "").strip()
    meta = _meta(job)
    location = ((job.get("location") or {}).get("name") or "").strip()
    offices = [o.get("name") for o in job.get("offices") or []]
    locations = uniq([location] + offices) if location else uniq(offices)
    body = html_to_text(job.get("content") or "")
    req = requirement_section(body)
    skills, skills_pref = extract_skills(body, is_html=False)
    return Job(
        source="greenhouse",
        site=f"https://boards.greenhouse.io/{token}",
        company=company,
        external_id=str(job["id"]),
        title=title,
        url=job.get("absolute_url") or "",
        fields=uniq(d.get("name") for d in job.get("departments") or []),
        occupations=uniq(v for k, v in meta.items() if k.lower().startswith("job category")),
        careers=infer_careers(title, req),
        employments=uniq([employment_label(v) for k, v in meta.items() if "employment" in k.lower()]),
        locations=locations,
        remote=any(w in " ".join(locations).lower() for w in REMOTE_WORDS),
        open_date=(job.get("first_published") or job.get("updated_at") or "")[:10],
        due_date=(job.get("application_deadline") or "")[:10],
        korea=is_korea(locations),
        skills=skills,
        skills_pref=skills_pref,
    )


def collect(token: str, company: str, fetcher) -> list[Job]:
    data = get_json(fetcher, API.format(token=token))
    if not isinstance(data, dict) or "jobs" not in data:
        raise SourceError("jobs 항목 없음")
    return [normalize(j, token, company) for j in data["jobs"] if j.get("id") is not None]
