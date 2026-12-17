"""대기업 그룹 통합 채용 포털 수집기.

SK·KT·삼성·CJ·네이버·카카오는 그룹(또는 회사)이 직접 운영하는 채용 사이트에 계열사 공고를 모아 둔다.
각 사이트가 화면에 목록을 그릴 때 부르는 목록 요청 한두 번으로 진행 중 공고를 모두 받는다.
상세 페이지(본문)는 읽지 않고 저장하지도 않는다. 회사 이름은 공고마다 계열사 이름을 쓴다.

포털마다 함수 하나: (사이트 주소, fetcher) → Job 목록. 하나라도 실패하면 SourceError로 사이트 전체를 실패 처리해
기존 공고가 잘못 마감되지 않게 한다.
"""
from __future__ import annotations

import html as htmllib
import json
import re
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

from collector.ats_common import API_MAX_BYTES, SourceError, employment_label, get_json
from collector.experience import infer_careers
from collector.models import Job, is_korea, uniq

KST = timezone(timedelta(hours=9))
MAX_PAGES = 30  # 목록 쪽수 상한 (무한 반복 방지)


def _json(page) -> dict | list:
    if page.error == "robots":
        raise SourceError("robots.txt가 수집을 막음")
    if not page.ok:
        raise SourceError(f"접속 실패({page.status or page.error})")
    try:
        return json.loads(page.html)
    except ValueError as e:
        raise SourceError(f"JSON 아님: {page.html[:80]!r}") from e


def ymd(text: str | None) -> str:
    """'2026년 12월 03일(목)', '2026.12.03', '20261203', '2026-12-03 00:00' → '2026-12-03'."""
    m = re.search(r"(\d{4})\D{0,3}(\d{1,2})\D{0,3}(\d{1,2})", text or "")
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else ""


def ms_date(ms) -> str:
    return datetime.fromtimestamp(ms / 1000, KST).strftime("%Y-%m-%d") if isinstance(ms, (int, float)) else ""


def career_labels(kind: str, title: str = "") -> list[str]:
    """포털의 '신입/경력/무관' 구분 + 제목의 연차를 라벨로."""
    k = (kind or "").replace(" ", "")
    out: list[str] = []
    if "무관" in k:
        out.append("경력무관")
    else:
        if "신입" in k or "인턴" in k:
            out.append("신입")
        if "경력" in k:
            out.append("경력")
    for label in infer_careers(title, ""):
        if label.startswith("경력") and "경력" in out:
            out[out.index("경력")] = label.replace(" (본문)", " (제목)")
        elif label.startswith("경력") and not out:
            out.append(label.replace(" (본문)", " (제목)"))
    return out


def _job(source: str, site: str, **kw) -> Job:
    kw["title"] = re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<br\s*/?>", " ", kw.get("title") or "", flags=re.I))).strip()
    kw.setdefault("korea", is_korea(kw.get("locations") or []))
    return Job(source=source, site=site, **kw)


# ── SK (skcareers.com): POST /Recruit/GetRecruitList 한 번에 전체
def collect_sk(site: str, fetcher) -> list[Job]:
    form = {"sort": "2", "searchText": "", "corpCode": "", "jobRole": "0", "recruitType": "", "workingType": "", "workingRegion": ""}
    data = _json(fetcher.post(f"{site}/Recruit/GetRecruitList", form, {"X-Requested-With": "XMLHttpRequest"}, API_MAX_BYTES))
    if not isinstance(data, dict) or not data.get("success"):
        raise SourceError("목록 응답이 success가 아님")
    jobs = []
    for d in data.get("list") or []:
        if (d.get("remainDay") or 0) < 0:
            continue
        title = d.get("title") or ""
        jobs.append(_job(
            "portal", site,
            company=(d.get("corpName") or "SK").strip(), external_id=str(d["noticeID"]), title=title,
            url=f"{site}/Recruit/Detail/{d['noticeID']}",
            occupations=uniq([d.get("jobRole")]),
            careers=career_labels(d.get("recruitType") or "", title),
            employments=uniq([employment_label(d.get("workingType") or "")]),
            locations=uniq([d.get("workingArea")]),
            open_date=ymd(d.get("start")), due_date=ymd(d.get("end")),
        ))
    if len(jobs) == 0 and data.get("totalCount"):
        raise SourceError("목록 수와 공고 수가 다름")
    return jobs


# ── 마이다스 JobDA(recruiter.co.kr) 공고 형식: KT·HD현대 포털이 같은 구조를 쓴다
def _jobda(d: dict, site: str, company: str) -> Job:
    title = d.get("recruitNoticeName") or d.get("title") or ""
    kind = d.get("recruitClassName") or ""
    sectors = d.get("recruitSectorList") or []
    due = ymd(d.get("receiveEndDatetime"))
    return _job(
        "portal", site,
        company=company, external_id=str(d["recruitNoticeSn"]), title=title,
        url=d.get("recruitNoticeUrl") or site,
        fields=uniq([d.get("recruitTypeName")]),
        occupations=uniq((s.get("job") or s.get("recruitSectorName")) for s in sectors[:8]),
        careers=career_labels(kind, title),
        employments=uniq([employment_label(kind)]) if re.search("계약|인턴|기간제", kind) else [],
        locations=uniq(s.get("area") for s in sectors)[:5],
        open_date=ymd(d.get("receiveStartDatetime")),
        due_date="" if due >= "2090" else due,  # 상시채용은 2099-12-31 같은 먼 날짜로 온다
    )


def _bracket_company(title: str) -> str:
    m = re.match(r"\s*\[([^\]]+)\]", title or "")
    return m.group(1).strip() if m else ""


# ── KT (recruit.kt.com): GET /api/recruit 쪽 단위 JSON
def collect_kt(site: str, fetcher) -> list[Job]:
    jobs = []
    for n in range(1, MAX_PAGES + 1):
        data = get_json(fetcher, f"{site}/api/recruit?currentPage={n}&pageSize=100&isInProgress=true&isContainsContents=false")
        if not isinstance(data, dict) or not data.get("isSuccess"):
            raise SourceError("목록 응답이 isSuccess가 아님")
        rows = data.get("data") or []
        jobs += [_jobda(d, site, (d.get("company") or "KT").strip()) for d in rows if d.get("isInProgress", True)]
        if len(rows) < 100:
            return jobs
    raise SourceError("쪽수가 너무 많음")


# ── HD현대 (recruit.hd.com): GET /api/v1/jobda/getRecruitNoticeList — 지난 공고까지 한 번에 오므로 날짜로 거른다
def collect_hd(site: str, fetcher) -> list[Job]:
    data = get_json(fetcher, f"{site}/api/v1/jobda/getRecruitNoticeList?isPost=true&LANG=KR")
    rows = data.get("data") if isinstance(data, dict) else None
    if rows is None:
        raise SourceError("data 없음")
    jobs = []
    for d in rows:
        if d.get("isInProgress") is False:
            continue
        sector_cos = [s.get("companyName") for s in d.get("recruitSectorList") or [] if s.get("companyName")]
        company = _bracket_company(d.get("recruitNoticeName")) or (max(set(sector_cos), key=sector_cos.count) if sector_cos else "HD현대")
        jobs.append(_jobda(d, site, company))
    return jobs


# ── 삼성 (samsungcareers.com): POST /hr/list.data → HTML 조각
def collect_samsung(site: str, fetcher) -> list[Job]:
    jobs: list[Job] = []
    for n in range(1, MAX_PAGES + 1):
        form = {"currentPageNo": str(n), "intNo": "0", "strVal": "", "strTxt": "", "strKey": "", "strCompany": "",
                "strType": "", "strOrderBy": "", "strEntity": ""}
        page = fetcher.post(f"{site}/hr/list.data", form)
        if page.error == "robots":
            raise SourceError("robots.txt가 수집을 막음")
        if not page.ok:
            raise SourceError(f"접속 실패({page.status or page.error})")
        soup = BeautifulSoup(page.html, "html.parser")
        cnt = soup.select_one(".divCnt")
        if cnt is None:
            raise SourceError("목록 형식이 바뀜 (divCnt 없음)")
        for li in soup.select("li"):
            a = li.select_one("a[data-value]")
            if not a:
                continue
            no = a["data-value"].replace(",", "")
            title = a.select_one(".title").get_text(" ", strip=True)
            info = [s.get_text(" ", strip=True) for s in a.select(".info span")]
            period = a.select_one(".period")
            start, _, end = (period.get_text(" ", strip=True) if period else "").partition("~")
            jobs.append(_job(
                "portal", site,
                company=a.select_one(".company").get_text(" ", strip=True), external_id=no, title=title,
                url=f"{site}/hr/?no={no}",
                occupations=uniq(f.get_text(" ", strip=True) for f in li.select(".flagWrap .flag.grey"))[:8],
                careers=career_labels(info[0] if info else "", title),
                employments=["인턴"] if info and "인턴" in info[0] else [],
                open_date=ymd(start), due_date=ymd(end),
            ))
        if n >= int(cnt.get("data-max") or 1):
            return jobs
    raise SourceError("쪽수가 너무 많음")


# ── CJ (recruit.cj.net): POST searchNewGonggoList.fo 한 번에 전체
CJ_TARGET = {"A": "신입", "B": "경력", "C": "인턴", "E": "신입 경력"}


def collect_cj(site: str, fetcher) -> list[Job]:
    data = _json(fetcher.post(f"{site}/recruit/ko/recruit/recruit/searchNewGonggoList.fo", {}, {"X-Requested-With": "XMLHttpRequest"},
                              API_MAX_BYTES))
    rows = data.get("ds_newRecruitList") if isinstance(data, dict) else None
    if rows is None:
        raise SourceError("ds_newRecruitList 없음")
    jobs = []
    for d in rows:
        if d.get("zz_close_yn") == "Y":
            continue
        title = d.get("zz_title") or ""
        kind = CJ_TARGET.get(d.get("zz_target_1") or "", "")
        loc = d.get("location_cd_nm") or ""
        jobs.append(_job(
            "portal", site,
            company=(d.get("compnm") or "CJ").strip(), external_id=str(d["zz_jo_num"]), title=title,
            url=f"{site}/recruit/ko/recruit/recruit/detail.fo?zz_jo_num={d['zz_jo_num']}",
            occupations=uniq([d.get("job_cd_nm")]) if d.get("job_cd_nm") not in ("직군별", "Specialist") else [],
            careers=career_labels(kind, title),
            employments=["인턴"] if kind == "인턴" else (["계약직"] if "계약직" in title else []),
            locations=[loc] if loc and loc not in ("지역별", "전국") else [],
            open_date=d.get("zz_str_dt_str", "").replace(".", "-") or ms_date(d.get("zz_str_dt")),
            due_date="" if d.get("zz_till_hire") == "Y" else ymd(d.get("zz_end_dt_str")),
        ))
    return jobs


# ── 네이버 (recruit.navercorp.com): GET /rcrt/loadJobList.do 10건씩
def collect_naver(site: str, fetcher) -> list[Job]:
    jobs: list[Job] = []
    total = None
    for n in range(MAX_PAGES):
        data = get_json(fetcher, f"{site}/rcrt/loadJobList.do?firstIndex={n * 10}")
        rows = data.get("list") if isinstance(data, dict) else None
        if rows is None:
            raise SourceError("list 없음")
        total = data.get("totalSize", total)
        for d in rows:
            title = d.get("annoSubject") or ""
            jobs.append(_job(
                "portal", site,
                company=(d.get("sysCompanyCdNm") or "NAVER").strip(), external_id=str(d["annoId"]), title=title,
                url=d.get("jobDetailLink") or f"{site}/rcrt/view.do?annoId={d['annoId']}",
                fields=uniq([d.get("classCdNm")]), occupations=uniq([d.get("subJobCdNm")]),
                careers=career_labels(d.get("entTypeCdNm") or "", title),
                employments=uniq([employment_label(d.get("empTypeCdNm") or "")]),
                open_date=ymd(d.get("staYmd")), due_date=ymd(d.get("endYmd")),
            ))
        if not rows or (total is not None and len(jobs) >= total):
            return jobs
    raise SourceError("쪽수가 너무 많음")


# ── 카카오 (careers.kakao.com): GET /public/api/job-list?company=ALL 쪽 단위
def collect_kakao(site: str, fetcher) -> list[Job]:
    jobs: list[Job] = []
    for n in range(1, MAX_PAGES + 1):
        data = get_json(fetcher, f"{site}/public/api/job-list?company=ALL&page={n}")
        rows = data.get("jobList") if isinstance(data, dict) else None
        if rows is None:
            raise SourceError("jobList 없음")
        for d in rows:
            if d.get("closeFlag") or d.get("privateFlag"):
                continue
            title = d.get("jobOfferTitle") or ""
            loc = d.get("locationName") or ""
            jobs.append(_job(
                "portal", site,
                company=(d.get("companyName") or "카카오").strip(), external_id=str(d["realId"]), title=title,
                url=f"{site}/jobs/{d['realId']}",
                fields=uniq([d.get("jobTypeName")]),
                occupations=uniq(s.get("skillSetName") for s in d.get("skillSetList") or []),
                careers=career_labels("신입" if "신입" in title else ("경력" if "경력" in title else ""), title),
                employments=uniq([employment_label(d.get("employeeTypeName") or "")]),
                locations=[loc] if loc else [],
                open_date=(d.get("regDate") or "")[:10], due_date=(d.get("endDate") or "")[:10],
            ))
        if n >= int(data.get("totalPage") or 1):
            return jobs
    raise SourceError("쪽수가 너무 많음")


# ── 한화 (hanwhain.com): 공고 API는 hwadm.hanwhain.com. 신입·경력·인턴 구분은 필터로만 알 수 있어 필터별로 한 번씩 더 묻는다
HANWHA_API = "https://hwadm.hanwhain.com/new-backend/portal/api/rcRecruit/search-rcrt"


def _hanwha_list(fetcher, flag: str | None) -> list[dict]:
    rows: list[dict] = []
    for n in range(MAX_PAGES):
        body = {"langCd": "ko", "searchText": "", "page": n, "size": 100}
        if flag:
            body[flag] = "Y"
        data = _json(fetcher.post(HANWHA_API, json_body=body, max_bytes=API_MAX_BYTES))
        d = data.get("data") if isinstance(data, dict) and data.get("success") else None
        if d is None:
            raise SourceError("목록 응답이 success가 아님")
        rows += d.get("list") or []
        if not d.get("hasNext"):
            return rows
    raise SourceError("쪽수가 너무 많음")


def collect_hanwha(site: str, fetcher) -> list[Job]:
    kinds: dict[int, set[str]] = {}
    for flag, label in (("rtNrcrtYn", "신입"), ("rtCarrYn", "경력"), ("rtIntnYn", "인턴"), ("rtTempWorkYn", "계약직")):
        for d in _hanwha_list(fetcher, flag):
            kinds.setdefault(d["rtSeq"], set()).add(label)
    jobs = []
    for d in _hanwha_list(fetcher, None):
        title = d.get("rtNm") or ""
        k = kinds.get(d["rtSeq"], set())
        jobs.append(_job(
            "portal", site,
            company=(d.get("sdNm") or "한화").strip(), external_id=str(d["rtSeq"]), title=title,
            url=f"{site}/portal/apply/recruit/detail?rtSeq={d['rtSeq']}",
            occupations=uniq(t.get("rttgNm") for t in d.get("tagList") or [])[:6],
            careers=career_labels(" ".join(x for x in ("신입", "경력", "인턴") if x in k), title),
            employments=[x for x in ("인턴", "계약직") if x in k],
            open_date=ymd(d.get("rtAcptStrtDttm")), due_date=ymd(d.get("rtAcptEndDttm")),
        ))
    return jobs


# ── 두산 (career.doosan.com): 서버가 그린 목록 페이지 한 장. 상세는 폼 전송이라 고유 주소가 없어 목록 주소로 연결
def collect_doosan(site: str, fetcher) -> list[Job]:
    list_url = f"{site}/dsp/sa/RecList.jsp"
    page = fetcher.get(list_url)
    if page.error == "robots":
        raise SourceError("robots.txt가 수집을 막음")
    if not page.ok:
        raise SourceError(f"접속 실패({page.status or page.error})")
    soup = BeautifulSoup(page.html, "html.parser")
    items = soup.select("ul.list-cont > li")
    if not items and "list-cont" not in page.html:
        raise SourceError("목록 형식이 바뀜 (list-cont 없음)")
    jobs = []
    for li in items:
        a = li.select_one("a.list-tit")
        m = re.search(r"goDetail\('(\d+)'", a.get("onclick", "") if a else "")
        if not m:
            continue
        co = li.select_one(".company")
        badge = li.select_one(".badge-type")
        kind = badge.get_text(" ", strip=True) if badge else ""
        company = (co.contents[0] if co and co.contents else "").strip() if co else ""
        title = li.select_one("strong").get_text(" ", strip=True)
        period = li.select_one(".deadline")
        dates = re.findall(r"\d{4}-\d{2}-\d{2}", period.get_text(" ", strip=True) if period else "")
        jobs.append(_job(
            "portal", site,
            company=re.sub(r"^\(주\)|\(주\)$", "", str(company)).strip() or "두산", external_id=m.group(1), title=title,
            url=list_url,
            careers=career_labels(kind, title),
            employments=["인턴"] if "인턴" in title else (["계약직"] if "계약" in kind else []),
            open_date=dates[0] if dates else "", due_date=dates[1] if len(dates) > 1 else "",
        ))
    return jobs


# ── 마이다스 recruiter.co.kr (잡플렉스): {회사}.recruiter.co.kr 채용 사이트들이 같은 공개 API를 쓴다.
# 회사 구분은 prefix 헤더(사이트 호스트)로 한다. 접수 중(IN_SUBMISSION) 공고만 쓴다.
RECRUITER_API = "https://api-recruiter.recruiter.co.kr/position/v1/jobflex"
RECRUITER_CAREER = {"NEW": "신입", "CAREER": "경력", "NEW_CAREER": "신입 경력", "ANY": "무관"}


def _recruiter_company(title: str, company: str, group: bool) -> str:
    """제목 앞 [대괄호]가 계열사 이름일 때만 쓴다. 단일 회사 사이트에서는 [경영지원담당]·[상시] 같은 부서·전형 이름이 오기 때문.
    group=True(그룹 사이트)면 대괄호를 그대로, 아니면 설정의 회사 이름과 앞 두 글자가 같을 때만 계열사로 본다."""
    b = _bracket_company(title)
    if b and (group or not company or b.replace(" ", "")[:2].lower() == company.replace(" ", "")[:2].lower()):
        return b
    return company


def collect_recruiter(site: str, fetcher, company: str = "", group: bool = False) -> list[Job]:
    host = site.split("//", 1)[-1].split("/", 1)[0]
    jobs: list[Job] = []
    for n in range(1, MAX_PAGES + 1):
        data = _json(fetcher.post(RECRUITER_API, headers={"prefix": host}, max_bytes=API_MAX_BYTES,
                                  json_body={"pageableRq": {"page": n, "size": 100}, "filter": {}}))
        if not isinstance(data, dict) or "list" not in data:
            raise SourceError(f"목록 응답 형식이 다름: {str(data)[:80]}")
        for d in data["list"]:
            if d.get("submissionStatus") != "IN_SUBMISSION" or d.get("openStatus") not in (None, "OPEN"):
                continue
            title = d.get("title") or ""
            kind = RECRUITER_CAREER.get(d.get("careerType") or "", d.get("classificationCode") or "")
            due = ymd(d.get("endDateTime"))
            jobs.append(_job(
                "portal", site,
                company=_recruiter_company(title, company, group) or host.split(".")[0], external_id=str(d["positionSn"]), title=title,
                url=f"{site}/career/jobs/{d['positionSn']}",
                careers=career_labels(kind, title),
                employments=["인턴"] if "인턴" in title else (["계약직"] if re.search("계약|기간제", title) else []),
                open_date=ymd(d.get("startDateTime")), due_date="" if due >= "2090" else due,
            ))
        if n >= int((data.get("pagination") or {}).get("totalPages") or 1):
            return jobs
    raise SourceError("쪽수가 너무 많음")


# ── 마이다스 recruiter.co.kr 구형 사이트(MRS2, /appsite/): 첫 화면이 부르는 getMainView 응답에 진행 중 공고 목록이 있다.
# robots.txt가 /appsite/만 허용하므로 그 경로만 쓴다.
def collect_recruiter_classic(site: str, fetcher, company: str = "") -> list[Job]:
    page = fetcher.get(f"{site}/appsite/company/index")
    if page.error == "robots":
        raise SourceError("robots.txt가 수집을 막음")
    if not page.ok:
        raise SourceError(f"접속 실패({page.status or page.error})")
    sn = re.search(r'id="appsiteSn" value="(\d+)"', page.html)
    st = re.search(r'id="settingType" value="([^"]*)"', page.html)
    if not sn:
        raise SourceError("appsiteSn 없음 (사이트 형식이 바뀜)")
    data = _json(fetcher.post(f"{site}/appsite/company/getMainView", {"appsiteSn": sn.group(1), "settingType": st.group(1) if st else ""},
                              {"X-Requested-With": "XMLHttpRequest"}, API_MAX_BYTES))
    if not isinstance(data, dict) or "menuList" not in data:
        raise SourceError(f"getMainView 응답 형식이 다름: {str(data)[:80]}")
    jobs = []
    for d in data.get("jobnoticeInProgressList") or []:
        if d.get("receiptState") != "접수중" or d.get("recruitTypeCode") in ("91", "RECOMMEND"):  # 추천 전형은 비밀번호 공고
            continue
        title = d.get("jobnoticeName") or ""
        jobs.append(_job(
            "portal", site,
            company=company or site.split("//")[-1].split(".")[0], external_id=str(d["jobnoticeSn"]), title=title,
            url=f"{site}/app/jobnotice/view?systemKindCode={d.get('systemKindCode') or 'MRS2'}&jobnoticeSn={d['jobnoticeSn']}",
            careers=career_labels("경력" if "경력" in title else ("신입" if "신입" in title else ""), title),
            employments=["인턴"] if "인턴" in title else (["계약직"] if re.search("계약|기간제|대체", title) else []),
            open_date=ymd(d.get("applyStartDate")), due_date=ymd(d.get("applyEndDate")),
        ))
    return jobs


COLLECTORS = {
    "sk": collect_sk,
    "kt": collect_kt,
    "samsung": collect_samsung,
    "cj": collect_cj,
    "naver": collect_naver,
    "kakao": collect_kakao,
    "hd": collect_hd,
    "hanwha": collect_hanwha,
    "doosan": collect_doosan,
    "recruiter": collect_recruiter,
    "recruiter_classic": collect_recruiter_classic,
}


def collect(kind: str, site: str, fetcher, skip_companies=(), today: str | None = None, company: str = "",
            group: bool = False) -> list[Job]:
    """skip_companies: 다른 소스(그리팅 등)로 이미 모으는 계열사. 같은 공고가 두 번 나오지 않게 뺀다.
    마감일이 지난 공고는 포털이 '진행 중'으로 내려줘도 뺀다 (KT처럼 채용 시 마감 공고가 오래 남는 곳이 있음)."""
    if kind not in COLLECTORS:
        raise SourceError(f"모르는 포털: {kind}")
    today = today or datetime.now(KST).strftime("%Y-%m-%d")
    skip = {c.replace(" ", "").lower() for c in skip_companies}
    return [
        j for j in (collect_recruiter(site.rstrip("/"), fetcher, company, group) if kind == "recruiter" else
                  COLLECTORS[kind](site.rstrip("/"), fetcher, company) if kind == "recruiter_classic" else COLLECTORS[kind](site.rstrip("/"), fetcher))
        if j.company.replace(" ", "").lower() not in skip and not (j.due_date and j.due_date < today)
    ]
