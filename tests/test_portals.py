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

    def post(self, url, data=None, headers=None, max_bytes=0, json_body=None):
        data = data if json_body is None else json_body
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


def test_hd_filters_by_date_and_finds_company():
    rows = [
        {"recruitNoticeSn": 1, "recruitNoticeName": "[HD한국조선해양] 제품 보안 경력 채용", "recruitClassName": "경력", "isInProgress": True,
         "recruitNoticeUrl": "https://hd.recruiter.co.kr/career/jobs/1", "receiveStartDatetime": "2026-12-01 00:00:00",
         "receiveEndDatetime": "2026-12-20 23:59:59", "recruitSectorList": [{"area": "성남", "job": "보안", "companyName": "HD한국조선해양"}]},
        {"recruitNoticeSn": 2, "recruitNoticeName": "경력사원 상시 모집", "recruitClassName": "기간제", "isInProgress": True,
         "receiveStartDatetime": "2024-01-01 00:00:00", "receiveEndDatetime": "2099-12-31 00:00:00",
         "recruitSectorList": [{"area": "울산", "companyName": "HD현대마린솔루션"}, {"area": "울산", "companyName": "HD현대마린솔루션"}]},
        {"recruitNoticeSn": 3, "recruitNoticeName": "[HD현대] 지난 공고", "recruitClassName": "경력", "isInProgress": True,
         "receiveStartDatetime": "2024-07-02 00:00:00", "receiveEndDatetime": "2024-08-13 13:30:59", "recruitSectorList": []},
    ]
    f = FakeFetcher(gets={"getRecruitNoticeList?isPost=true&LANG=KR": json.dumps({"data": rows})})
    jobs = portals.collect("hd", "https://recruit.hd.com", f, today=TODAY)
    assert [(j.company, j.occupations, j.locations, j.employments, j.due_date) for j in jobs] == [
        ("HD한국조선해양", ["보안"], ["성남"], [], "2026-12-20"),
        ("HD현대마린솔루션", [], ["울산"], ["계약직"], ""),
    ]


def test_hanwha_tags_career_kinds_from_filters():
    def page(rows):
        return json.dumps({"success": True, "data": {"hasNext": False, "list": rows}})

    a = {"rtSeq": 1, "sdNm": "한화시스템/ICT", "rtNm": "[한화시스템/ICT] 클라우드 개발", "rtAcptStrtDttm": "2026.12.07 17:20",
         "rtAcptEndDttm": "2026.12.31 23:59", "tagList": [{"rttgNm": "클라우드"}]}
    b = {"rtSeq": 2, "sdNm": "한화생명", "rtNm": "2027년 신입 채용", "rtAcptStrtDttm": "2026.12.01 10:00", "rtAcptEndDttm": "2026.12.20 15:00"}

    def answer(body):
        return page({"rtCarrYn": [a], "rtNrcrtYn": [b]}.get(next((k for k in body if k.startswith("rt")), ""), [] if len(body) > 4 else [a, b]))

    f = FakeFetcher(posts={"search-rcrt": answer})
    jobs = portals.collect("hanwha", "https://www.hanwhain.com", f, today=TODAY)
    assert [(j.company, j.careers, j.occupations, j.url, j.due_date) for j in jobs] == [
        ("한화시스템/ICT", ["경력"], ["클라우드"], "https://www.hanwhain.com/portal/apply/recruit/detail?rtSeq=1", "2026-12-31"),
        ("한화생명", ["신입"], [], "https://www.hanwhain.com/portal/apply/recruit/detail?rtSeq=2", "2026-12-20"),
    ]


DOOSAN = """<ul class="list-cont"><li>
<a href="javascript:void(0);" onclick="goDetail('1000368054', 'C_REC_MGT_04', 'C_REC_TYPE_02', 'IB000000');" class="list-tit">
<div class="company">(주)두산-디지털이노베이션<span class="badge-type">경력</span></div>
<strong>SAP ERP 분야별 경력채용</strong><div class="deadline">2026-12-10 ~ 2026-12-27</div></a></li></ul>"""


def test_doosan():
    jobs = portals.collect("doosan", "https://career.doosan.com", FakeFetcher(gets={"/dsp/sa/RecList.jsp": DOOSAN}), today=TODAY)
    assert [(j.company, j.external_id, j.title, j.careers, j.open_date, j.due_date) for j in jobs] == [
        ("두산-디지털이노베이션", "1000368054", "SAP ERP 분야별 경력채용", ["경력"], "2026-12-10", "2026-12-27")]


def test_recruiter_uses_prefix_header_and_keeps_open_submissions():
    seen = []

    class F(FakeFetcher):
        def post(self, url, data=None, headers=None, max_bytes=0, json_body=None):
            seen.append(headers["prefix"])
            return super().post(url, data, headers, max_bytes, json_body)

    rows = [
        {"positionSn": 1, "title": "[GS리테일] 데이터 엔지니어 경력 채용", "submissionStatus": "IN_SUBMISSION", "openStatus": "OPEN",
         "careerType": "CAREER", "startDateTime": "2026-12-16T14:30:00", "endDateTime": "2026-12-29T23:59:59"},
        {"positionSn": 2, "title": "지난 공고", "submissionStatus": "POST_SUBMISSION", "openStatus": "OPEN", "careerType": "NEW"},
        {"positionSn": 3, "title": "인재 상시 등록", "submissionStatus": "IN_SUBMISSION", "openStatus": "OPEN", "careerType": "ANY",
         "startDateTime": "2024-01-01T00:00:00", "endDateTime": "2099-12-31T00:00:00"},
    ]
    f = F(posts={"/position/v1/jobflex": json.dumps({"pagination": {"totalPages": 1}, "list": rows})})
    jobs = portals.collect("recruiter", "https://gsretail.recruiter.co.kr", f, today=TODAY, company="GS리테일")
    assert seen == ["gsretail.recruiter.co.kr"]
    assert [(j.company, j.url, j.careers, j.due_date) for j in jobs] == [
        ("GS리테일", "https://gsretail.recruiter.co.kr/career/jobs/1", ["경력"], "2026-12-29"),
        ("GS리테일", "https://gsretail.recruiter.co.kr/career/jobs/3", ["경력무관"], ""),
    ]


def test_recruiter_classic_reads_main_view():
    index = '<input type="hidden" id="appsiteSn" value="8190"/><input type="hidden" id="settingType" value="B"/>'
    view = {"menuList": [], "jobnoticeInProgressList": [
        {"jobnoticeSn": 274587, "jobnoticeName": "DBA 경력직 수시채용", "receiptState": "접수중", "systemKindCode": "MRS2",
         "recruitTypeCode": "GENERAL", "applyStartDate": "2026-12-04 14:00:00", "applyEndDate": "2026-12-31 23:59:59"},
        {"jobnoticeSn": 2, "jobnoticeName": "마감", "receiptState": "접수마감", "recruitTypeCode": "GENERAL"},
        {"jobnoticeSn": 3, "jobnoticeName": "추천 전형", "receiptState": "접수중", "recruitTypeCode": "RECOMMEND"},
    ]}
    f = FakeFetcher(gets={"/appsite/company/index": index}, posts={"/appsite/company/getMainView": json.dumps(view)})
    jobs = portals.collect("recruiter_classic", "https://shinhands.recruiter.co.kr", f, today=TODAY, company="신한DS")
    assert [(j.company, j.careers, j.url, j.due_date) for j in jobs] == [
        ("신한DS", ["경력"], "https://shinhands.recruiter.co.kr/app/jobnotice/view?systemKindCode=MRS2&jobnoticeSn=274587", "2026-12-31")]
    assert f.calls[1][2] == {"appsiteSn": "8190", "settingType": "B"}


@pytest.mark.parametrize("title,company,group,out", [
    ("[경영지원담당] 관리직 경력채용", "현대모비스", False, "현대모비스"),
    ("[GS네트웍스] 물류 채용", "GS리테일", False, "GS네트웍스"),
    ("[티캐스트] PD 채용", "태광그룹", True, "티캐스트"),
    ("상시 채용", "샘표", False, "샘표"),
])
def test_recruiter_company(title, company, group, out):
    assert portals._recruiter_company(title, company, group) == out
