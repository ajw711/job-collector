"""나인하이어 수집기 테스트 (오프라인, 실제 페이지 구조를 줄인 예시)."""
import json

import pytest

from collector import ninehire
from survey.detect_ats import Page

SITE = "https://recruit.acme.co.kr"


def rec(key, title, status="in_progress", active=True, career=None, emp=("full_time",), place="에이씨미 본사",
        address="서울특별시 강남구", deadline="until_filled", end=None):
    return {
        "recruitmentId": f"id-{key}", "addressKey": key, "title": title, "externalTitle": title,
        "status": status, "jobPostingIsActive": active, "isListExposed": True,
        "career": career if career is not None else {"type": "experienced", "range": {"over": 3, "below": 0}},
        "employmentType": list(emp), "deadlineType": deadline, "endAt": end,
        "jobLocations": [{"placeName": place, "addressName": address}],
        "jobGroup": {"title": "Tech"}, "jobTask": {"title": "Backend Engineer"}, "affiliation": {"title": "에이씨미"},
        "createdAt": "2026-12-01T16:00:00.000Z", "reception": "<p>본문</p>",
    }


def next_data(page_props):
    return f'<script id="__NEXT_DATA__" type="application/json">{json.dumps({"props": {"pageProps": page_props}})}</script>'


def list_page(results, count=None):
    key = '@"getHomepageJobPostings",page:1,countPerPage:10,fixedRecruitmentIds:@,'
    return next_data({"jobPostingsFallback": {key: {"count": count if count is not None else len(results), "results": results}}})


def sitemap(keys):
    return "<urlset>" + "".join(f"<url><loc>{SITE}/job_posting/{k}</loc></url>" for k in keys) + f"<url><loc>{SITE}/recruit</loc></url></urlset>"


class FakeFetcher:
    def __init__(self, pages, fail=()):
        self.pages, self.fail, self.calls = pages, set(fail), []

    def get(self, url):
        self.calls.append(url.removeprefix(SITE))
        path = url.removeprefix(SITE)
        if path in self.fail:
            return Page(url, url, 503, "")
        body = self.pages.get(path)
        return Page(url, url, 200 if body else 404, body or "")


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(ninehire, "DETAIL_DELAY", 0)
    monkeypatch.setattr(ninehire, "RETRY_WAITS", (0, 0))


def test_list_page_then_details_for_the_rest():
    f = FakeFetcher({
        "/sitemap.xml": sitemap(["a", "b", "c", "d"]),
        "/recruit": list_page([rec("a", "백엔드 개발자"), rec("b", "프론트엔드 개발자")], count=4),
        "/job_posting/c": next_data({"recruitment": rec("c", "데이터 엔지니어")}),
        "/job_posting/d": next_data({"recruitment": rec("d", "마감된 공고", active=False)}),
    })
    jobs, memo = ninehire.collect(SITE, "에이씨미", f, "/recruit")
    assert sorted(j.title for j in jobs) == ["데이터 엔지니어", "백엔드 개발자", "프론트엔드 개발자"]
    assert "/job_posting/a" not in f.calls and "/job_posting/c" in f.calls  # 목록에 있던 건 상세를 안 읽음
    assert memo == {"listed_total": 4, "sitemap": 4}


def test_normalize_fields():
    j = ninehire.normalize(
        rec("k", "[에이씨미] 백엔드 개발자", career={"type": "experienced", "range": {"over": 3, "below": 7}},
            emp=("contractor",), deadline="custom_deadline", end="2027-01-03T14:59:59.000Z"),
        SITE, "에이씨미")
    assert (j.source, j.external_id, j.url) == ("ninehire", "id-k", f"{SITE}/job_posting/k")
    assert j.careers == ["경력 3~7년"] and j.employments == ["계약직"]
    assert j.fields == ["Tech"] and j.occupations == ["Backend Engineer"] and j.division == "에이씨미"
    assert j.due_date == "2027-01-03"  # KST 날짜
    assert j.open_date == "2026-12-02"  # UTC 16시 = KST 다음 날 01시
    assert j.korea


@pytest.mark.parametrize(
    "career, label",
    [({"type": "newcomer"}, "신입"), ({"type": "irrelevant"}, "경력무관"),
     ({"type": "experienced", "range": {"over": 5, "below": 0}}, "경력 5년+"), ({"type": "experienced"}, "경력"), (None, "")],
)
def test_career_labels(career, label):
    assert ninehire.career_label(career) == label


def test_deadline_only_for_custom_deadline():
    j = ninehire.normalize(rec("k", "x", deadline="open_ended", end="2026-11-24T23:20:50.086Z"), SITE, "x")
    assert j.due_date == ""


def test_overseas_by_place_name():
    j = ninehire.normalize(rec("k", "x", place="Tmaxsoft Japan", address="東京都港区"), SITE, "x")
    assert not j.korea


def test_detail_failure_fails_whole_site():
    f = FakeFetcher({"/sitemap.xml": sitemap(["a", "b"]), "/": list_page([rec("a", "QA")], count=2)}, fail={"/job_posting/b"})
    with pytest.raises(ninehire.NinehireError, match="503"):
        ninehire.collect(SITE, "x", f)


def test_missing_sitemap_with_partial_list_is_an_error():
    f = FakeFetcher({"/": list_page([rec("a", "QA")], count=17)})
    with pytest.raises(ninehire.NinehireError, match="17건 중 1건"):
        ninehire.collect(SITE, "x", f)


def test_detail_404_is_skipped():
    f = FakeFetcher({"/sitemap.xml": sitemap(["a", "gone"]), "/": list_page([rec("a", "QA")], count=1)})
    jobs, _ = ninehire.collect(SITE, "x", f)
    assert [j.title for j in jobs] == ["QA"]


def test_known_postings_are_not_fetched_again():
    from dataclasses import asdict

    old = ninehire.normalize(rec("b", "이미 아는 공고"), SITE, "x")
    f = FakeFetcher({"/sitemap.xml": sitemap(["a", "b"]), "/": list_page([rec("a", "QA")], count=2)})
    jobs, _ = ninehire.collect(SITE, "x", f, known={old.url: asdict(old) | {"key": old.key, "missed_days": 0}})
    assert sorted(j.title for j in jobs) == ["QA", "이미 아는 공고"]
    assert "/job_posting/b" not in f.calls
