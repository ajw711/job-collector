"""수집기 공통 데이터 모델."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

KOREA = re.compile(r"korea|seoul|서울|판교|pangyo|\bKR\b|한국", re.I)
FOREIGN = re.compile(
    r"taiwan|taipei|taoyuan|hsinchu|japan|tokyo|osaka|日本|東京|china|beijing|shanghai|shenzhen|hong\s*kong|"
    r"india|bengaluru|bangalore|hyderabad|singapore|vietnam|hanoi|ho\s*chi\s*minh|indonesia|jakarta|thailand|"
    r"philippines|manila|usa|united\s*states|california|santa\s*clara|san\s*(francisco|jose|mateo)|seattle|"
    r"new\s*york|austin|texas|canada|toronto|london|\buk\b|germany|berlin|france|paris|portugal|lisbon|"
    r"netherlands|amsterdam|ireland|dublin|australia|sydney|mexico|brazil|\bUS\b|\bJP\b|\bTW\b|\bIN\b",
    re.I,
)


def is_korea(locations: list[str]) -> bool:
    """국내 근무 공고인지. 위치가 비었거나 한국 지명이 있거나, 해외 지명이 없으면 국내로 본다."""
    text = " ".join(locations)
    return not text or bool(KOREA.search(text)) or not FOREIGN.search(text)


def uniq(values) -> list[str]:
    out: list[str] = []
    for v in values:
        if v and v not in out:
            out.append(v)
    return out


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
    korea: bool = True  # 국내 근무 공고인지 (해외 법인 공고 구분용)
    # 본문에서 뽑은 기술 태그 (본문 자체는 저장하지 않는다). None = 아직 본문을 못 읽음
    skills: list[str] | None = None  # 주요 업무·자격 요건에 나온 기술
    skills_pref: list[str] | None = None  # 우대 사항에만 나온 기술

    @property
    def key(self) -> str:
        return f"{self.source}:{self.site}:{self.external_id}"


def job_from_record(rec: dict) -> Job:
    """저장된 기록(jobs.json 한 행)에서 Job을 다시 만든다. 이미 아는 공고의 상세 페이지를 다시 읽지 않을 때 쓴다."""
    from dataclasses import fields

    return Job(**{f.name: rec[f.name] for f in fields(Job) if f.name in rec})
