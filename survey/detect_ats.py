"""채용 시스템(ATS) 판별기.

companies.yaml 의 회사마다 채용 페이지를 찾아, 그 회사가 어떤 채용 시스템
(그리팅, Greenhouse, Lever, 자체 사이트 …)을 쓰는지 판별한다.
결과는 results/ats_survey.csv 와 results/SUMMARY.md 로 저장된다.

판별 순서
  A. companies.yaml 에 careers 주소가 있으면 그 페이지를 연다.
  B. 없거나 판별이 안 되면 홈페이지에서 '채용/careers' 링크를 찾아 따라간다.
  C. 그래도 모르면 Greenhouse·Lever 공개 API와 그리팅 서브도메인을 slug로 찔러 본다.

예의 지키기: 모든 요청 전에 robots.txt 를 확인하고, 회사당 요청은 몇 번으로 제한한다.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from urllib import robotparser
from urllib.parse import urljoin, urlparse

import requests
import urllib3
import yaml
from bs4 import BeautifulSoup

USER_AGENT = "job-collector-survey/0.1 (+https://github.com/ajw711/job-collector)"
UA_TOKEN = "job-collector-survey"
TIMEOUT = 15
MAX_BYTES = 2_000_000
MAX_CAREER_LINKS = 3

# 채용 시스템별 호스트. 위에 있을수록 점수가 같을 때 우선한다.
ATS_HOSTS: dict[str, tuple[str, ...]] = {
    "greeting": ("greetinghr.com",),
    "ninehire": ("ninehire.com", "ninehire.site"),
    "greenhouse": ("greenhouse.io", "grnh.se"),
    "lever": ("lever.co",),
    "ashby": ("ashbyhq.com",),
    "workday": ("myworkdayjobs.com",),
    "smartrecruiters": ("smartrecruiters.com",),
    "recruiter": ("recruiter.co.kr",),  # 마이다스 인재경영 recruiter
    "teamtailor": ("teamtailor.com",),
    "workable": ("workable.com",),
    "notion": ("notion.site", "oopy.io"),  # 노션(우피) 채용 페이지
    "wanted": ("wanted.co.kr",),  # 원티드에만 공고를 올리는 경우
}

ATS_LABELS = {
    "greeting": "그리팅",
    "ninehire": "나인하이어",
    "greenhouse": "Greenhouse",
    "lever": "Lever",
    "ashby": "Ashby",
    "workday": "Workday",
    "smartrecruiters": "SmartRecruiters",
    "recruiter": "마이다스 recruiter",
    "teamtailor": "Teamtailor",
    "workable": "Workable",
    "notion": "노션 페이지",
    "wanted": "원티드만 사용",
    "self_hosted": "자체 채용 사이트",
    "unknown": "판별 실패 (채용 페이지 못 찾음)",
    "unreachable": "접속 실패 (주소 확인 필요)",
    "robots_blocked": "robots.txt로 차단됨",
}

# 어디에서 발견됐는지에 따른 가중치
WEIGHTS = {"iframe": 50, "form": 50, "a": 10, "script": 5, "link": 5, "text": 3}

CAREER_HREF = re.compile(r"career|recruit|jobs?\b|hiring|join[-_/]?us|/join\b", re.I)
CAREER_TEXT = re.compile(r"채용|인재\s*영입|입사\s*지원|커리어|합류|careers?|recruit|jobs?\b|hiring|join\s*us", re.I)
URL_IN_TEXT = re.compile(r"(?:https?:)?//[a-z0-9.-]+\.[a-z]{2,}[^\s\"'<>\\)]*", re.I)


# ---------------------------------------------------------------- 판별 로직

def match_ats(url: str) -> str | None:
    """URL의 호스트가 어떤 채용 시스템인지 돌려준다."""
    if url.startswith("//"):
        url = "https:" + url
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
    except ValueError:  # 깨진 링크(예: 잘못된 IPv6 표기)는 무시
        return None
    if not host:
        return None
    for ats, suffixes in ATS_HOSTS.items():
        for suffix in suffixes:
            if host == suffix or host.endswith("." + suffix):
                if ats == "wanted" and not re.match(r"/(company|wd)/", parsed.path or ""):
                    continue  # 원티드 메인 링크 같은 건 무시
                return ats
    return None


def extract_urls(html: str, base: str) -> list[tuple[str, str]]:
    """페이지 안의 URL을 (url, 발견 위치) 목록으로 뽑는다."""
    found: list[tuple[str, str]] = []
    soup = BeautifulSoup(html, "html.parser")
    for tag, attr, kind in (
        ("iframe", "src", "iframe"),
        ("form", "action", "form"),
        ("a", "href", "a"),
        ("script", "src", "script"),
        ("link", "href", "link"),
    ):
        for el in soup.find_all(tag):
            value = el.get(attr)
            if value:
                try:
                    found.append((urljoin(base, value.strip()), kind))
                except ValueError:
                    continue
    for m in URL_IN_TEXT.finditer(html):
        found.append((m.group(0), "text"))
    return found


def detect(final_url: str, html: str) -> tuple[str | None, str, str]:
    """페이지 한 장으로 채용 시스템을 판별한다. (ats, 근거, 신뢰도)"""
    ats = match_ats(final_url)
    if ats:
        return ats, final_url, "high"
    scores: Counter[str] = Counter()
    evidence: dict[str, tuple[int, str]] = {}
    for url, kind in extract_urls(html, final_url):
        ats = match_ats(url)
        if not ats:
            continue
        w = WEIGHTS[kind]
        scores[ats] += w
        if w > evidence.get(ats, (0, ""))[0]:
            evidence[ats] = (w, url)
    if not scores:
        return None, "", ""
    order = list(ATS_HOSTS)
    best = max(scores, key=lambda a: (scores[a], -order.index(a)))
    confidence = "high" if evidence[best][0] >= 50 else "medium"
    return best, evidence[best][1], confidence


def career_links(html: str, base: str) -> list[str]:
    """홈페이지에서 채용 페이지로 보이는 링크를 점수순으로 돌려준다."""
    soup = BeautifulSoup(html, "html.parser")
    scored: dict[str, int] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        try:
            url = urljoin(base, href)
            parsed = urlparse(url)
            target = parsed.path + " " + (parsed.hostname or "")
        except ValueError:
            continue
        text = a.get_text(" ", strip=True)[:60]
        score = 0
        if CAREER_TEXT.search(text):
            score += 2
        if CAREER_HREF.search(target):
            score += 1
        if match_ats(url):
            score += 5
        if score:
            scored[url] = max(score, scored.get(url, 0))
    return sorted(scored, key=lambda u: -scored[u])


def greenhouse_token(url: str) -> str | None:
    m = re.search(r"greenhouse\.io/(?:v1/boards/|embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)", url)
    if m and m.group(1) not in {"embed", "v1", "jobs"}:
        return m.group(1)
    m = re.search(r"[?&]for=([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else None


def lever_slug(url: str) -> str | None:
    m = re.search(r"lever\.co/(?:v0/postings/)?([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else None


# ---------------------------------------------------------------- 네트워크

@dataclass
class Page:
    url: str
    final_url: str = ""
    status: int = 0
    html: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 400 and bool(self.html)


def _longest_match_first(rp: robotparser.RobotFileParser) -> None:
    """RFC 9309: 여러 규칙이 맞으면 가장 긴(구체적인) 경로 규칙을 따른다.
    파이썬 robotparser는 먼저 나온 규칙을 쓰므로, 'Disallow: /' 다음 'Allow: /appsite/' 같은 파일을 잘못 읽는다.
    규칙을 경로 길이 순(같으면 Allow 먼저)으로 다시 정렬해 표준대로 판정되게 한다."""
    for entry in [*rp.entries, *([rp.default_entry] if rp.default_entry else [])]:
        entry.rulelines.sort(key=lambda r: (-len(r.path), not r.allowance))


class Fetcher:
    """robots.txt를 지키는 HTTP 클라이언트. 수집기도 같은 클래스를 다른 봇 이름으로 쓴다."""

    def __init__(self, user_agent: str = USER_AGENT, ua_token: str = UA_TOKEN) -> None:
        self.ua_token = ua_token
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": user_agent, "Accept-Language": "ko,en;q=0.8"})
        self._robots: dict[str, robotparser.RobotFileParser | None] = {}
        self._lock = threading.Lock()

    def allowed(self, url: str) -> bool:
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        with self._lock:
            cached = origin in self._robots
            rp = self._robots.get(origin)
        if not cached:
            rp = robotparser.RobotFileParser()
            try:
                r = self.session.get(origin + "/robots.txt", timeout=TIMEOUT)
                if r.status_code == 200 and "text" in r.headers.get("content-type", "text"):
                    rp.parse(r.text.splitlines())
                    _longest_match_first(rp)
                else:
                    rp = None  # robots.txt 없음 → 허용
            except requests.RequestException:
                rp = None
            with self._lock:
                self._robots[origin] = rp
        return rp is None or rp.can_fetch(self.ua_token, url)

    def get(self, url: str, max_bytes: int = MAX_BYTES) -> Page:
        page = Page(url)
        if not self.allowed(url):
            page.error = "robots"
            return page
        try:
            r = self.session.get(url, timeout=TIMEOUT, allow_redirects=True, stream=True)
            page.status = r.status_code
            page.final_url = r.url
            ctype = r.headers.get("content-type", "")
            if "html" in ctype or "json" in ctype or "xml" in ctype or ctype.startswith("text/") or not ctype:
                page.html = r.raw.read(max_bytes, decode_content=True).decode(r.encoding or "utf-8", "replace")
            r.close()
        except (requests.RequestException, urllib3.exceptions.HTTPError, OSError) as e:
            # 본문을 읽는 도중 끊기면 requests가 아니라 urllib3 예외가 난다
            page.error = type(e).__name__
        return page

    def post(self, url: str, data: dict | None = None, headers: dict | None = None, max_bytes: int = MAX_BYTES,
             json_body: dict | None = None) -> Page:
        """폼(data) 또는 JSON(json_body) POST. 채용 포털 중 목록을 POST로만 주는 곳(SK, 삼성, CJ, 한화)에 쓴다.
        robots.txt도 똑같이 지킨다."""
        page = Page(url)
        if not self.allowed(url):
            page.error = "robots"
            return page
        try:
            r = self.session.post(url, data=data, json=json_body, headers=headers or {}, timeout=TIMEOUT, stream=True)
            page.status = r.status_code
            page.final_url = r.url
            page.html = r.raw.read(max_bytes, decode_content=True).decode(r.encoding or "utf-8", "replace")
            r.close()
        except (requests.RequestException, urllib3.exceptions.HTTPError, OSError) as e:
            # 본문을 읽는 도중 끊기면 requests가 아니라 urllib3 예외가 난다
            page.error = type(e).__name__
        return page

    def json(self, url: str):
        if not self.allowed(url):
            return None
        try:
            r = self.session.get(url, timeout=TIMEOUT)
            return r.json() if r.status_code == 200 else None
        except (requests.RequestException, ValueError):
            return None


# ---------------------------------------------------------------- 회사 단위 조사

@dataclass
class Result:
    name: str
    category: str
    domain: str
    ats: str = ""
    confidence: str = ""
    careers_url: str = ""
    evidence: str = ""
    job_count: str = ""
    note: str = ""


def slug_candidates(company: dict) -> list[str]:
    slugs = list(company.get("slugs") or [])
    base = (company.get("domain") or "").split(".")[0].lower()
    if base and base not in {"www", "corp", "about", "careers", "career", "recruit"}:
        slugs.append(base)
    seen, out = set(), []
    for s in slugs:
        s = s.lower()
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def enrich(res: Result, fetcher: Fetcher) -> None:
    """Greenhouse·Lever면 공개 API로 공고 수까지 확인한다."""
    if res.ats == "greenhouse":
        token = greenhouse_token(res.evidence)
        data = fetcher.json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs") if token else None
        if data and "jobs" in data:
            res.job_count = str(len(data["jobs"]))
            res.confidence = "high"
    elif res.ats == "lever":
        slug = lever_slug(res.evidence)
        data = fetcher.json(f"https://api.lever.co/v0/postings/{slug}?mode=json") if slug else None
        if isinstance(data, list):
            res.job_count = str(len(data))
            res.confidence = "high"


def probe(company: dict, res: Result, fetcher: Fetcher) -> bool:
    """slug로 공개 API·그리팅 서브도메인을 찔러 본다."""
    for slug in slug_candidates(company):
        data = fetcher.json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
        if data and "jobs" in data:
            res.ats, res.confidence, res.job_count = "greenhouse", "high", str(len(data["jobs"]))
            res.evidence = f"https://boards.greenhouse.io/{slug}"
            return True
        data = fetcher.json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
        if isinstance(data, list) and data:
            res.ats, res.confidence, res.job_count = "lever", "high", str(len(data))
            res.evidence = f"https://jobs.lever.co/{slug}"
            return True
        page = fetcher.get(f"https://{slug}.career.greetinghr.com/")
        if page.ok and "greetinghr.com" in page.final_url:
            title = ""
            m = re.search(r"<title[^>]*>(.*?)</title>", page.html, re.S | re.I)
            if m:
                title = re.sub(r"\s+", " ", m.group(1)).strip()[:80]
            name_hit = company["name"].split("(")[0].strip() in title
            res.ats, res.evidence = "greeting", page.final_url
            res.confidence = "medium" if name_hit else "low"
            res.note = f"slug 추측으로 발견, 페이지 제목: {title}"
            res.careers_url = page.final_url
            return True
    return False


def survey_company(company: dict, fetcher: Fetcher) -> Result:
    res = Result(company["name"], company.get("cat", ""), company.get("domain", ""))
    tried: set[str] = set()
    robots_hit = False

    def check(url: str) -> Page:
        nonlocal robots_hit
        tried.add(url)
        page = fetcher.get(url)
        if page.error == "robots":
            robots_hit = True
        if page.ok:
            ats, ev, conf = detect(page.final_url, page.html)
            if ats:
                res.ats, res.evidence, res.confidence = ats, ev, conf
                res.careers_url = res.careers_url or page.final_url
        return page

    # A. 알려진 채용 페이지
    if company.get("careers"):
        page = check(company["careers"])
        if page.ok and not res.ats:
            res.careers_url = page.final_url
            for link in career_links(page.html, page.final_url)[:MAX_CAREER_LINKS]:
                if match_ats(link):
                    res.ats, res.evidence, res.confidence = match_ats(link), link, "medium"
                    break
        elif not page.ok:
            res.note = f"careers 주소 접속 실패({page.status or page.error})"

    # B. 홈페이지 → 채용 링크
    home = None
    if not res.ats and res.domain:
        for url in (f"https://{res.domain}/", f"https://www.{res.domain}/", f"http://{res.domain}/"):
            if url.startswith("https://www.www."):
                continue
            home = check(url)
            if home.ok or res.ats:
                break
        if home and home.ok and not res.ats:
            links = career_links(home.html, home.final_url)
            for link in links:
                if match_ats(link):
                    res.ats, res.evidence, res.confidence = match_ats(link), link, "medium"
                    res.careers_url = link
                    break
            if not res.ats:
                for link in links[:MAX_CAREER_LINKS]:
                    if link in tried:
                        continue
                    page = check(link)
                    if res.ats:
                        break
                    if page.ok and not res.careers_url:
                        res.careers_url = page.final_url

    # C. slug 찔러 보기
    if not res.ats:
        probe(company, res, fetcher)

    if res.ats:
        enrich(res, fetcher)
    elif res.careers_url:
        res.ats = "self_hosted"
        res.note = res.note or "채용 페이지는 찾았지만 외부 채용 시스템 흔적 없음 (JS로 불러오는 경우 놓칠 수 있음)"
    elif home is not None and not home.ok:
        res.ats = "robots_blocked" if robots_hit and not home.status else "unreachable"
        res.note = res.note or f"홈페이지 접속 실패({home.status or home.error})"
    else:
        res.ats = "unknown"
        res.note = res.note or "홈페이지에서 채용 링크를 찾지 못함"
    return res


# ---------------------------------------------------------------- 출력

def write_csv(results: list[Result], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[fl.name for fl in fields(Result)])
        w.writeheader()
        for r in results:
            w.writerow(asdict(r))


def summary_markdown(results: list[Result]) -> str:
    total = len(results)
    counts = Counter(r.ats for r in results)
    lines = [
        "# 채용 시스템(ATS) 분포 조사 결과",
        "",
        f"- 조사 회사 수: **{total}곳**",
        "- 생성: `python -m survey.detect_ats` (GitHub Actions)",
        "",
        "## 시스템별 분포",
        "",
        "| 채용 시스템 | 회사 수 | 비율 |",
        "|---|---:|---:|",
    ]
    for ats, n in counts.most_common():
        lines.append(f"| {ATS_LABELS.get(ats, ats)} | {n} | {n / total:.0%} |")

    # 수집기를 많이 커버하는 순서로 만들면 누적 몇 %인지
    external = [(a, n) for a, n in counts.most_common() if a in ATS_HOSTS]
    if external:
        lines += ["", "## 수집기 우선순위 (외부 채용 시스템만)", "", "| 순서 | 시스템 | 회사 수 | 누적 커버 |", "|---:|---|---:|---:|"]
        acc = 0
        for i, (a, n) in enumerate(external, 1):
            acc += n
            lines.append(f"| {i} | {ATS_LABELS[a]} | {n} | {acc / total:.0%} |")

    by_cat: dict[str, Counter[str]] = defaultdict(Counter)
    for r in results:
        by_cat[r.category][r.ats] += 1
    lines += ["", "## 분야별", "", "| 분야 | 회사 수 | 주요 시스템 |", "|---|---:|---|"]
    for cat, c in sorted(by_cat.items(), key=lambda kv: -sum(kv[1].values())):
        top = ", ".join(f"{ATS_LABELS.get(a, a)} {n}" for a, n in c.most_common(3))
        lines.append(f"| {cat} | {sum(c.values())} | {top} |")

    lines += ["", "## 시스템별 회사 목록", ""]
    grouped: dict[str, list[Result]] = defaultdict(list)
    for r in results:
        grouped[r.ats].append(r)
    for ats, _ in counts.most_common():
        names = ", ".join(
            r.name + (f"({r.job_count})" if r.job_count else "") + ("?" if r.confidence == "low" else "")
            for r in grouped[ats]
        )
        lines.append(f"- **{ATS_LABELS.get(ats, ats)}**: {names}")
    lines += [
        "",
        "괄호 안 숫자는 공개 API로 확인한 현재 공고 수, `?`는 slug 추측으로만 찾아 확인이 필요한 곳.",
        "",
        "## 손볼 곳",
        "",
        "`unreachable`, `unknown`은 companies.yaml의 domain/careers 주소를 고치면 다음 실행에서 다시 판별된다.",
        "",
    ]
    for r in results:
        if r.ats in {"unreachable", "unknown", "robots_blocked"} or r.confidence == "low":
            lines.append(f"- {r.name} (`{r.domain}`): {r.note}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="회사별 채용 시스템(ATS) 판별")
    ap.add_argument("--companies", default="companies.yaml")
    ap.add_argument("--out", default="results")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only", help="이름에 이 문자열이 들어간 회사만 (디버깅용)")
    args = ap.parse_args(argv)

    companies = yaml.safe_load(Path(args.companies).read_text(encoding="utf-8"))["companies"]
    if args.only:
        companies = [c for c in companies if args.only in c["name"]]
    fetcher = Fetcher()

    def run(c: dict) -> Result:
        try:
            r = survey_company(c, fetcher)
        except Exception as e:  # 한 회사 실패가 전체를 멈추지 않게
            r = Result(c["name"], c.get("cat", ""), c.get("domain", ""), ats="unknown", note=f"오류: {e!r}")
        print(f"{r.ats:>14}  {r.name}", file=sys.stderr, flush=True)
        return r

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(run, companies))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    write_csv(results, out / "ats_survey.csv")
    (out / "SUMMARY.md").write_text(summary_markdown(results), encoding="utf-8")
    print(f"done: {len(results)} companies → {out}/", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
