"""Greenhouse·Lever 수집기와 본문 경력 추정 테스트 (오프라인, 실제 API 모양을 줄인 예시)."""
import html
import json

import pytest

from collector import greenhouse, lever
from collector.ats_common import SourceError, employment_label
from collector.experience import html_to_text, infer_careers, requirement_section
from collector.models import is_korea
from survey.detect_ats import Page


# ── 본문 경력 추정
def test_only_requirement_section_counts():
    text = "주요 업무\n팀 리딩 10년 이상 된 조직\n자격 요건\n백엔드 경력 3년 이상\n우대 사항\n경력 7년 이상이면 좋음"
    assert infer_careers("백엔드", requirement_section(text)) == ["경력 3년+ (본문)"]


def test_no_section_means_no_guess():
    assert requirement_section("회사 소개\n2015년 설립, 10년 이상 성장") == ""
    assert infer_careers("백엔드", "") == []


@pytest.mark.parametrize(
    "req, expected",
    [
        ("Requirements\n- 5+ years of experience in Go", ["경력 5년+ (본문)"]),
        ("- 3-5 years of experience\n- 7+ years preferred", ["경력 3년+ (본문)"]),  # 가장 낮은 값
        ("관련 경력 2~4년 이상", ["경력 2년+ (본문)"]),
        ("実務経験3年以上", ["경력 3년+ (본문)"]),
        ("신입 또는 경력 무관", ["신입 가능 (본문)"]),
        ("50년 이상의 역사", []),  # 20년 넘는 값은 연차가 아님
    ],
)
def test_year_patterns(req, expected):
    assert infer_careers("Engineer", req) == expected


def test_title_years():
    assert infer_careers("[Finance Div.] 회계팀원 (5년 이상 / 계약직)", "") == ["경력 5년+ (본문)"]


def test_html_double_escaped():
    raw = html.escape("<p>Qualifications</p><ul><li>4+ years</li></ul><h3>Benefits</h3>")
    assert "4+ years" in requirement_section(html_to_text(raw))


def test_employment_and_korea():
    assert employment_label("Regular(Full-time)") == "정규직"
    assert employment_label("시니어/정규직") == "정규직"
    assert employment_label("AX Consultant 전환형 Intern") == "인턴"
    assert employment_label("契約社員") == "계약직"
    assert is_korea(["Seoul, South Korea"]) and is_korea(["Pangyo"]) and is_korea([])
    assert not is_korea(["Taipei, Taiwan"]) and not is_korea(["Remote - US"])


# ── Greenhouse
GH_JOB = {
    "id": 101,
    "title": "Backend Engineer",
    "absolute_url": "https://job-boards.greenhouse.io/acme/jobs/101",
    "location": {"name": "Seoul, South Korea"},
    "offices": [{"name": "Seoul"}],
    "departments": [{"name": "Engineering"}],
    "metadata": [
        {"name": "Employment Type", "value": "Full-time"},
        {"name": "Job Category - Tech", "value": "Server"},
        {"name": "Job Category - Art", "value": None},
    ],
    "first_published": "2026-11-24T04:51:53-05:00",
    "application_deadline": None,
    "content": html.escape("<h3>Basic Qualifications</h3><ul><li>6+ years</li></ul><h3>Preferred</h3><li>10+ years</li>"),
}


def test_greenhouse_normalize():
    j = greenhouse.normalize(GH_JOB, "acme", "에이크미")
    assert (j.source, j.site, j.external_id) == ("greenhouse", "https://boards.greenhouse.io/acme", "101")
    assert j.locations == ["Seoul, South Korea", "Seoul"] and j.korea
    assert j.fields == ["Engineering"] and j.occupations == ["Server"] and j.employments == ["정규직"]
    assert j.careers == ["경력 6년+ (본문)"]
    assert j.open_date == "2026-11-24" and j.due_date == ""
    assert not hasattr(j, "content")  # 본문은 저장하지 않음


def test_greenhouse_overseas():
    j = greenhouse.normalize(GH_JOB | {"location": {"name": "Taipei, Taiwan"}, "offices": []}, "acme", "x")
    assert not j.korea


# ── Lever
LV_POST = {
    "id": "abc-1",
    "text": "[신사업] CRM Growth Specialist",
    "categories": {"commitment": "시니어/정규직", "department": "Korea(HQ)", "team": "Marketing",
                   "location": "Gangnam District, Seoul", "allLocations": ["Gangnam District, Seoul"]},
    "createdAt": 1795068588623,
    "country": "KR",
    "workplaceType": "hybrid",
    "hostedUrl": "https://jobs.lever.co/acme/abc-1",
    "lists": [
        {"text": "어떤 업무를 담당하나요?", "content": "<li>10년 이상 쌓인 데이터 분석</li>"},
        {"text": "어떤 경력과 역량이 필요한가요?", "content": "<li>관련 실무 경력 2년 이상</li>"},
        {"text": "이런 점이 있으면 더 좋아요", "content": "<li>5년 이상 리딩 경험</li>"},
    ],
}


def test_lever_normalize():
    j = lever.normalize(LV_POST, "acme", "에이크미")
    assert (j.source, j.site, j.url) == ("lever", "https://jobs.lever.co/acme", "https://jobs.lever.co/acme/abc-1")
    assert j.careers == ["경력 2년+ (본문)"]  # 담당업무·우대사항의 연차는 무시
    assert j.employments == ["정규직"] and j.occupations == ["Marketing"] and j.korea and not j.remote
    assert j.open_date == "2026-11-19"


def test_lever_country_decides_korea():
    assert not lever.normalize(LV_POST | {"country": "JP"}, "acme", "x").korea


# ── 수집 (가짜 fetcher)
class FakeFetcher:
    def __init__(self, body, status=200, error=""):
        self.body, self.status, self.error = body, status, error

    def get(self, url, max_bytes=0):
        return Page(url, url, self.status, self.body, self.error)


def test_collect_ok():
    assert len(greenhouse.collect("acme", "x", FakeFetcher(json.dumps({"jobs": [GH_JOB]})))) == 1
    assert len(lever.collect("acme", "x", FakeFetcher(json.dumps([LV_POST])))) == 1


@pytest.mark.parametrize(
    "fetcher",
    [FakeFetcher("", 404), FakeFetcher('{"jobs": [', 200), FakeFetcher("", 0, "robots"), FakeFetcher('{"status": 404}')],
)
def test_collect_errors(fetcher):
    with pytest.raises(SourceError):
        greenhouse.collect("acme", "x", fetcher)
