"""그리팅 파서와 상태 병합 테스트 (네트워크 없음, 가짜 데이터)."""
import json

import pytest

from collector import greeting
from collector.run import merge

SITE = "https://acme.career.greetinghr.com"


def opening(oid, title, career=None, employment="FULL_TIME_WORKER", place=None, due=None):
    return {
        "openingId": oid,
        "title": title,
        "openDate": "2026-12-01T00:00:00Z",
        "dueDate": due,
        "workspaceDivision": {"division": "일반"},
        "openingJobPosition": {
            "openingJobPositions": [
                {
                    "workspaceField": {"field": "테크"},
                    "workspaceOccupation": {"occupation": "백엔드"},
                    "workspaceJob": None,
                    "workspacePlace": place or {"location": "역삼", "workFromHome": False},
                    "jobPositionCareer": career or {"careerType": "EXPERIENCED", "careerFrom": 3, "careerTo": None},
                    "jobPositionEmployment": {"employmentType": employment},
                }
            ]
        },
    }


def page(openings, status="success"):
    data = {
        "props": {
            "pageProps": {
                "careerBaseInfo": {"workspace": {"id": 1, "name": "에이씨미 채용"}},
                "dehydratedState": {
                    "queries": [
                        {"queryKey": ["publicCareer", "getCareerBaseInfo", "acme"], "state": {"data": {}}},
                        {"queryKey": ["openings"], "state": {"status": status, "data": openings}},
                    ]
                },
            }
        }
    }
    return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script></html>'


def test_parse_and_normalize():
    html = page([
        opening(10, " 백엔드 엔지니어 "),
        opening(11, "인턴", career={"careerType": "NOT_MATTER"}, employment="INTERN_WORKER",
                place={"location": "판교", "workFromHome": True}, due="2026-12-31T14:59:59Z"),
    ])
    workspace, raw = greeting.parse_page(html)
    assert workspace == "에이씨미 채용" and len(raw) == 2
    a, b = (greeting.normalize(o, SITE, "에이씨미") for o in raw)
    assert a.title == "백엔드 엔지니어"
    assert a.url == f"{SITE}/o/10"
    assert a.careers == ["경력 3년+"] and a.employments == ["정규직"]
    assert a.fields == ["테크"] and a.occupations == ["백엔드"] and a.locations == ["역삼"]
    assert b.careers == ["경력무관"] and b.employments == ["인턴"] and b.remote is True
    assert b.due_date == "2026-12-31" and a.due_date == ""


def test_career_labels():
    assert greeting.career_label({"careerType": "EXPERIENCED", "careerFrom": 2, "careerTo": 5}) == "경력 2~5년"
    assert greeting.career_label({"careerType": "NEW"}) == "신입"
    assert greeting.career_label({"careerType": "SOMETHING_NEW"}) == "SOMETHING_NEW"  # 모르는 값은 그대로
    assert greeting.career_label(None) == ""


def test_empty_opening_list_is_valid():
    assert greeting.parse_page(page([]))[1] == []


@pytest.mark.parametrize("html", ["<html>no data</html>", page([], status="error")])
def test_not_greeting(html):
    with pytest.raises(greeting.NotGreetingSite):
        greeting.parse_page(html)


class FakeFetcher:
    """경로별로 정해 둔 응답을 돌려주는 가짜 fetcher."""

    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url):
        from survey.detect_ats import Page

        self.calls.append(url)
        html = self.pages.get(url.removeprefix(SITE))
        return Page(url, url, 200 if html else 404, html or "")


def test_collect_falls_back_when_root_is_404():
    f = FakeFetcher({"/ko/home": page([opening(7, "QA")])})
    jobs, ws = greeting.collect(SITE, "에이씨미", f)
    assert [j.external_id for j in jobs] == ["7"] and ws == "에이씨미 채용"
    assert f.calls == [SITE + "/", SITE + "/ko/home"]


def test_collect_reports_last_error_when_all_paths_fail():
    with pytest.raises(greeting.NotGreetingSite, match="404"):
        greeting.collect(SITE, "에이씨미", FakeFetcher({}))


def job(oid, site=SITE):
    return greeting.normalize(opening(oid, f"job{oid}"), site, "에이씨미")


def test_merge_tracks_new_seen_closed():
    day1 = merge({}, [job(1), job(2)], {SITE}, "2026-12-01")
    assert {r["first_seen"] for r in day1.values()} == {"2026-12-01"}

    day2 = merge(day1, [job(2), job(3)], {SITE}, "2026-12-02")
    by_id = {r["external_id"]: r for r in day2.values()}
    assert by_id["1"]["closed_at"] == "" and by_id["1"]["missed_days"] == 1  # 하루 안 보임 → 아직 마감 아님
    assert by_id["2"]["first_seen"] == "2026-12-01" and by_id["2"]["last_seen"] == "2026-12-02"
    assert by_id["3"]["first_seen"] == "2026-12-02"

    day3 = merge(day2, [job(2), job(3)], {SITE}, "2026-12-03")
    assert {r["external_id"]: r for r in day3.values()}["1"]["closed_at"] == "2026-12-03"  # 이틀 연속 → 마감


def test_merge_counts_missed_once_per_day():
    day1 = merge({}, [job(1)], {SITE}, "2026-12-01")
    run1 = merge(day1, [], {SITE}, "2026-12-02")
    run2 = merge(run1, [], {SITE}, "2026-12-02")  # 같은 날 한 번 더 실행
    rec = list(run2.values())[0]
    assert rec["missed_days"] == 1 and rec["closed_at"] == ""


def test_merge_reappearing_job_resets_and_reopens():
    day1 = merge({}, [job(1)], {SITE}, "2026-12-01")
    day2 = merge(day1, [], {SITE}, "2026-12-02")
    day3 = merge(day2, [job(1)], {SITE}, "2026-12-03")  # 다시 보임 → 카운트 초기화
    rec = list(day3.values())[0]
    assert rec["missed_days"] == 0 and rec["closed_at"] == "" and rec["first_seen"] == "2026-12-01"
    closed = merge(merge(day3, [], {SITE}, "2026-12-04"), [], {SITE}, "2026-12-05")
    reopened = merge(closed, [job(1)], {SITE}, "2026-12-06")  # 마감 뒤 재게시 → 다시 진행 중
    assert list(closed.values())[0]["closed_at"] == "2026-12-05" and list(reopened.values())[0]["closed_at"] == ""


def test_merge_keeps_jobs_when_site_failed():
    day1 = merge({}, [job(1)], {SITE}, "2026-12-01")
    day2 = merge(day1, [], set(), "2026-12-02")  # 사이트 접속 실패
    assert list(day2.values())[0]["closed_at"] == ""


def test_merge_drops_sites_removed_from_sources():
    day1 = merge({}, [job(1)], {SITE}, "2026-12-01")
    assert merge(day1, [], set(), "2026-12-02", known_sites={"https://other"}) == {}
    assert len(merge(day1, [], set(), "2026-12-02", known_sites={SITE})) == 1


def test_merge_drops_old_closed():
    day1 = merge({}, [job(1)], {SITE}, "2026-01-01")
    day3 = merge(merge(day1, [], {SITE}, "2026-01-02"), [], {SITE}, "2026-01-03")
    assert list(day3.values())[0]["closed_at"] == "2026-01-03"
    later = merge(day3, [], {SITE}, "2026-06-01")
    assert later == {}


# ── 첫 화면이 닫히고 공고 목록이 회사 자체 사이트에 있는 경우 (오늘의집)
def opening_page(oid, title, status="OPEN"):
    o = opening(oid, title)
    data = {
        "openingsInfo": {k: v for k, v in o.items() if k != "openingJobPosition"} | {"status": status, "detail": "<p>본문</p>"},
        "jobPositionSetting": {"jobPositions": o["openingJobPosition"]["openingJobPositions"]},
    }
    q = {"queryKey": ["career", "getOpeningById", {"openingId": oid}], "state": {"status": "success", "data": {"success": True, "data": data}}}
    nd = {"props": {"pageProps": {"dehydratedState": {"queries": [q]}}}}
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps(nd)}</script>'


LIST_URL = "https://www.acme.com/careers/"


class ListFetcher(FakeFetcher):
    def get(self, url):
        if url == LIST_URL:
            from survey.detect_ats import Page

            self.calls.append(url)
            html = self.pages.get(url)
            return Page(url, url, 200 if html else 404, html or "")
        return super().get(url)


def test_collect_via_list_page(monkeypatch):
    monkeypatch.setattr(greeting, "DETAIL_DELAY", 0)
    links = "".join(f'<a href="{SITE}/ko/o/{i}">x</a>' for i in (1, 2, 3, 1)) + '<a href="https://other.career.greetinghr.com/o/9">y</a>'
    f = ListFetcher({
        LIST_URL: links,
        "/ko/o/1": opening_page(1, "백엔드 개발자"),
        "/ko/o/2": opening_page(2, "마감된 공고", status="CLOSED"),
        # 3번은 404 → 이미 내려간 공고
    })
    jobs, _ = greeting.collect(SITE, "에이씨미", f, list_page=LIST_URL)
    assert [(j.external_id, j.title) for j in jobs] == [("1", "백엔드 개발자")]
    assert jobs[0].careers == ["경력 3년+"] and jobs[0].url == f"{SITE}/o/1"
    assert SITE + "/" not in f.calls  # 닫힌 첫 화면은 시도하지 않음


def test_collect_via_list_page_fails_whole_site_on_error(monkeypatch):
    from survey.detect_ats import Page

    monkeypatch.setattr(greeting, "DETAIL_DELAY", 0)
    monkeypatch.setattr(greeting, "RETRY_WAITS", (0, 0))

    class Broken(ListFetcher):
        def get(self, url):
            if url.endswith("/o/2"):
                return Page(url, url, 503, "")
            return super().get(url)

    f = Broken({LIST_URL: f'<a href="{SITE}/o/1"></a><a href="{SITE}/o/2"></a>', "/ko/o/1": opening_page(1, "QA")})
    with pytest.raises(greeting.NotGreetingSite, match="503"):
        greeting.collect(SITE, "에이씨미", f, list_page=LIST_URL)


def test_collect_via_list_page_retries_transient_refusal(monkeypatch):
    from survey.detect_ats import Page

    monkeypatch.setattr(greeting, "DETAIL_DELAY", 0)
    monkeypatch.setattr(greeting, "RETRY_WAITS", (0, 0))

    class Flaky(ListFetcher):
        tries = 0

        def get(self, url):
            if url.endswith("/o/1") and Flaky.tries < 1:
                Flaky.tries += 1
                return Page(url, url, 403, "")
            return super().get(url)

    f = Flaky({LIST_URL: f'<a href="{SITE}/o/1"></a>', "/ko/o/1": opening_page(1, "QA")})
    jobs, _ = greeting.collect(SITE, "에이씨미", f, list_page=LIST_URL)
    assert [j.title for j in jobs] == ["QA"]


def test_collect_via_list_page_reuses_known_records(monkeypatch):
    from dataclasses import asdict

    monkeypatch.setattr(greeting, "DETAIL_DELAY", 0)
    f = ListFetcher({LIST_URL: f'<a href="{SITE}/o/1"></a><a href="{SITE}/o/2"></a>', "/ko/o/2": opening_page(2, "새 공고")})
    old = greeting.normalize(opening(1, "이미 아는 공고"), SITE, "에이씨미")
    known = {old.url: asdict(old) | {"key": old.key, "first_seen": "2026-12-01", "closed_at": ""}}
    jobs, _ = greeting.collect(SITE, "에이씨미", f, list_page=LIST_URL, known=known)
    assert sorted(j.title for j in jobs) == ["새 공고", "이미 아는 공고"]
    assert not any(c.endswith("/o/1") for c in f.calls)  # 아는 공고는 상세를 다시 읽지 않음
