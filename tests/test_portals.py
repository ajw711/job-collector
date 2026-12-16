"""대기업 채용 포털 수집기 테스트 (오프라인, 실제 응답 구조를 줄인 예시)."""
import json

import pytest

from collector import portals
from collector.ats_common import SourceError
from survey.detect_ats import Page


class FakeFetcher:
    def __init__(self, gets=None, posts=None):
        self.gets, self.posts, self.calls = gets or {}, posts or {}, []

    def get(self, url, max_bytes=0):
        self.calls.append(("GET", url))
        body = next((v for k, v in self.gets.items() if url.endswith(k)), None)
        return Page(url, url, 200 if body else 404, body or "")

    def post(self, url, data, headers=None, max_bytes=0):
        self.calls.append(("POST", url, data))
        body = next((v for k, v in self.posts.items() if url.endswith(k)), None)
        if callable(body):
            body = body(data)
        return Page(url, url, 200 if body else 404, body or "")


TODAY = "2026-12-16"


def test_sk():
    rows = [
        {"noticeID": "R1", "title": "Data Engineer 영입", "jobRole": "Data", "recruitType": "경력", "workingType": "정규",
         "workingArea": "서울", "remainDay": 5, "corpName": "SK주식회사(AX)", "start": "2026년 12월 01일(화)", "end": "2026년 12월 31일(목)"},
        {"noticeID": "R2", "title": "신입 채용", "jobRole": "기타", "recruitType": "신입", "workingType": "계약",
         "workingArea": "충청", "remainDay": -1, "corpName": "SK임업", "start": "2026년 11월 01일(일)", "end": "2026년 12월 15일(화)"},
    ]
    f = FakeFetcher(posts={"/Recruit/GetRecruitList": json.dumps({"success": True, "totalCount": 2, "list": rows})})
    jobs = portals.collect("sk", "https://www.skcareers.com/", f, today=TODAY)
    assert [(j.company, j.title, j.careers, j.employments, j.open_date, j.due_date) for j in jobs] == [
        ("SK주식회사(AX)", "Data Engineer 영입", ["경력"], ["정규직"], "2026-12-01", "2026-12-31")]
    assert jobs[0].url == "https://www.skcareers.com/Recruit/Detail/R1" and jobs[0].source == "portal"
    assert f.calls[0][2]["jobRole"] == "0"  # 빈 값이면 서버가 오류 페이지를 준다


def test_kt_drops_past_deadline_and_reads_sectors():
    rows = [
        {"recruitNoticeSn": 1, "recruitNoticeName": "[kt cloud] 경력직 채용(3년 이상)", "company": "kt cloud", "isInProgress": True,
         "recruitClassName": "경력", "recruitTypeName": "일반채용", "recruitNoticeUrl": "https://kt.recruiter.co.kr/career/jobs/1",
         "recruitSectorList": [{"recruitSectorName": "DC구축"}], "receiveStartDatetime": "2026-12-10 00:00:00",
         "receiveEndDatetime": "2026-12-17 23:59:59"},
        {"recruitNoticeSn": 2, "recruitNoticeName": "지난 공고", "company": "BC카드", "isInProgress": True, "recruitClassName": "신입",
         "recruitSectorList": [], "receiveStartDatetime": "2026-04-30 00:00:00", "receiveEndDatetime": "2026-05-11 00:00:00"},
    ]
    f = FakeFetcher(gets={"isContainsContents=false": json.dumps({"isSuccess": True, "data": rows})})
    jobs = portals.collect("kt", "https://recruit.kt.com", f, today=TODAY)
    assert [(j.company, j.occupations, j.careers, j.due_date) for j in jobs] == [
        ("kt cloud", ["DC구축"], ["경력 3년+ (제목)"], "2026-12-17")]


SAMSUNG = """<input type="hidden" class="divCnt" data-value="1" data-max="1">
<li><div><div><a href="/#none" data-value="23,669"><p class="company">  삼성E&amp;A</p><h3 class="title">경력사원 채용 </h3>
<p class="info"><span> 경력 </span><span class="period"> 2026.12.15 ~ 2026.12.28 </span></p></a></div>
<div class="flagWrap"><span class="flag blue">D-12</span><span class="flag grey">플랜트 시공관리</span></div></div></li>"""


def test_samsung():
    jobs = portals.collect("samsung", "https://www.samsungcareers.com", FakeFetcher(posts={"/hr/list.data": SAMSUNG}), today=TODAY)
    assert [(j.company, j.external_id, j.url, j.occupations, j.careers, j.due_date) for j in jobs] == [
        ("삼성E&A", "23669", "https://www.samsungcareers.com/hr/?no=23669", ["플랜트 시공관리"], ["경력"], "2026-12-28")]


def test_samsung_format_change_is_an_error():
    with pytest.raises(SourceError, match="divCnt"):
        portals.collect("samsung", "https://www.samsungcareers.com", FakeFetcher(posts={"/hr/list.data": "<html>점검 중</html>"}))


def test_cj_skips_closed_and_handles_till_hire():
    rows = [
        {"zz_jo_num": "1", "zz_title": "[경력] Technical Architect", "compnm": "CJ올리브네트웍스", "zz_target_1": "B", "zz_close_yn": "N",
         "job_cd_nm": "프로젝트 TA", "location_cd_nm": "서울", "zz_str_dt_str": "2026.09.08", "zz_end_dt_str": None, "zz_till_hire": "Y"},
        {"zz_jo_num": "2", "zz_title": "마감", "compnm": "CJ푸드빌", "zz_target_1": "A", "zz_close_yn": "Y"},
        {"zz_jo_num": "3", "zz_title": "TVING 채용", "compnm": "TVING", "zz_target_1": "E", "zz_close_yn": "N", "job_cd_nm": "직군별",
         "location_cd_nm": "전국", "zz_str_dt_str": "2026.12.10", "zz_end_dt_str": "2027.01.10", "zz_till_hire": "N"},
    ]
    f = FakeFetcher(posts={"searchNewGonggoList.fo": json.dumps({"ds_newRecruitList": rows})})
    jobs = portals.collect("cj", "https://recruit.cj.net", f, today=TODAY)
    assert [(j.company, j.careers, j.occupations, j.locations, j.due_date) for j in jobs] == [
        ("CJ올리브네트웍스", ["경력"], ["프로젝트 TA"], ["서울"], ""),
        ("TVING", ["신입", "경력"], [], [], "2027-01-10"),
    ]


def test_naver_pages_until_total():
    def row(i):
        return {"annoId": i, "annoSubject": f"공고 {i}", "sysCompanyCdNm": "NAVER", "entTypeCdNm": "경력", "empTypeCdNm": "정규",
                "classCdNm": "Tech", "subJobCdNm": "Backend", "staYmd": "20261201", "endYmd": "20261231"}

    f = FakeFetcher(gets={
        "firstIndex=0": json.dumps({"list": [row(i) for i in range(10)], "totalSize": 12}),
        "firstIndex=10": json.dumps({"list": [row(10), row(11)], "totalSize": 12}),
    })
    jobs = portals.collect("naver", "https://recruit.navercorp.com", f, today=TODAY)
    assert len(jobs) == 12 and jobs[0].fields == ["Tech"] and jobs[0].occupations == ["Backend"]
    assert len(f.calls) == 2


def test_kakao_skips_companies_collected_elsewhere():
    def row(rid, company, title="백엔드 개발자 (경력)"):
        return {"realId": rid, "jobOfferTitle": title, "companyName": company, "jobTypeName": "테크", "locationName": "판교",
                "employeeTypeName": "정규직", "skillSetList": [{"skillSetName": "Server"}], "regDate": "2026-12-01T10:00:00", "endDate": None}

    f = FakeFetcher(gets={
        "page=1": json.dumps({"totalPage": 2, "jobList": [row("P-1", "카카오"), row("P-2", "카카오모빌리티")]}),
        "page=2": json.dumps({"totalPage": 2, "jobList": [row("P-3", "카카오페이", "신입 크루 모집")]}),
    })
    jobs = portals.collect("kakao", "https://careers.kakao.com", f, skip_companies=["카카오모빌리티"], today=TODAY)
    assert [(j.company, j.url, j.careers) for j in jobs] == [
        ("카카오", "https://careers.kakao.com/jobs/P-1", ["경력"]),
        ("카카오페이", "https://careers.kakao.com/jobs/P-3", ["신입"]),
    ]


def test_unknown_kind():
    with pytest.raises(SourceError):
        portals.collect("lg", "https://careers.lg.com", FakeFetcher())


@pytest.mark.parametrize("text,out", [
    ("2026년 12월 03일(목)", "2026-12-03"), ("2026.4.3", "2026-04-03"), ("20261231", "2026-12-31"), ("", ""),
])
def test_ymd(text, out):
    assert portals.ymd(text) == out
