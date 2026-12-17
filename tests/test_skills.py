from collector import greenhouse, lever, ninehire
from collector.models import Job
from collector.run import fill_skills
from collector.skills import extract, find, split_preferred


def test_find_basic_and_false_positives():
    assert find("Java, Spring Boot, JPA 경험") == ["Java", "Spring", "JPA"]
    assert "Java" not in find("JavaScript 개발 경험")
    assert find("Go 언어 또는 Golang") == ["Go"]
    assert "Go" not in find("go to market, 고객과 함께")
    assert "Kubernetes" in find("k8s 운영 경험") and "Kubernetes" in find("EKS 환경")
    assert find("C++ / C# 가능자") == ["C++", "C#"]
    assert find("Spark 경험") == ["Spark"] and find("spark joy") == []


def test_split_preferred_keeps_sections_after_preferred():
    text = "자격 요건\nJava\n우대 사항\nKafka\n전형 절차\n서류 → Python 과제"
    main, pref = split_preferred(text)
    assert "Kafka" in pref and "Kafka" not in main
    assert "Java" in main and "Python" in main  # 우대 사항 뒤 구역은 다시 본문으로


def test_extract_required_vs_preferred():
    body = "<h3>자격 요건</h3><ul><li>Java/Spring 3년 이상</li></ul><h3>우대 사항</h3><ul><li>Kubernetes, Spring Cloud</li></ul>"
    assert extract(body) == (["Java", "Spring"], ["Kubernetes"])  # 필수에도 있는 Spring은 우대에서 뺀다


def test_greenhouse_normalize_sets_skills():
    job = {"id": 1, "title": "Backend Engineer", "content": "&lt;p&gt;Requirements: Python, AWS&lt;/p&gt;&lt;p&gt;Nice to have: Kafka&lt;/p&gt;"}
    j = greenhouse.normalize(job, "acme", "Acme")
    assert (j.skills, j.skills_pref) == (["Python", "AWS"], ["Kafka"])


def test_lever_normalize_uses_list_titles():
    p = {"id": "x", "text": "BE", "categories": {}, "descriptionPlain": "React 서비스 팀",
         "lists": [{"text": "자격요건", "content": "<li>Kotlin</li>"}, {"text": "우대사항", "content": "<li>Redis</li>"}]}
    j = lever.normalize(p, "acme", "Acme")
    assert (j.skills, j.skills_pref) == (["Kotlin", "React"], ["Redis"])


def test_ninehire_detail_adds_skills_without_body():
    html = ('<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"recruitment":'
            '{"addressKey":"k","status":"in_progress"},"jobPosting":{"content":"<p>Node.js, MySQL</p>"}}}}</script>')
    rec = ninehire.detail_posting(html)
    assert rec["skills"] == ["Node.js", "MySQL"] and "content" not in rec
    assert ninehire.skills_from_detail(html) == (["Node.js", "MySQL"], [])


class Page:
    def __init__(self, ok, html=""):
        self.ok, self.html, self.status, self.error = ok, html, 200 if ok else 500, ""


class FakeFetcher:
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get(self, url):
        self.calls.append(url)
        return self.pages.get(url, Page(False))


def _job(eid, **kw):
    return Job(source="ninehire", site="https://x", company="X", external_id=eid, title="t",
               url=f"https://x/job_posting/{eid}", **kw)


def test_fill_skills_reuses_previous_then_fetches_new_within_limit():
    html = ('<script id="__NEXT_DATA__" type="application/json">{"props":{"pageProps":{"recruitment":'
            '{"addressKey":"b"},"jobPosting":{"content":"Java"}}}}</script>')
    old, new, failing, over = _job("a"), _job("b"), _job("c"), _job("d")
    prev = {old.key: {"skills": ["Go"], "skills_pref": []}}
    f = FakeFetcher({"https://x/job_posting/b": Page(True, html)})
    n = fill_skills([old, new, failing, over], prev, f, limit=2, delay=0)
    assert old.skills == ["Go"]  # 지난 기록 재사용 (다시 안 읽음)
    assert new.skills == ["Java"]
    assert failing.skills is None and over.skills is None  # 실패·한도 초과는 다음 날 다시
    assert n == 2 and f.calls == ["https://x/job_posting/b", "https://x/job_posting/c"]


def test_fill_skills_skips_sources_with_body_in_list():
    j = Job(source="portal", site="s", company="c", external_id="1", title="t", url="u")
    f = FakeFetcher({})
    assert fill_skills([j], {}, f, delay=0) == 0 and f.calls == []


def test_go_only_as_language():
    assert find("Go Further Together: We're one team") == []
    assert find("Python, Go, or C++") == ["Go", "Python", "C++"]
    assert "Go" in find("Go 언어 기반 서버") and "Go" in find("Go or Java")
    assert "AI Agent" not in find("보험 에이전트 영업") and "AI Agent" in find("멀티 에이전트 오케스트레이션")


def test_common_english_words_are_not_skills():
    assert find("You react quickly in spring, bring unity, and take the helm") == []
    assert find("물류 컨테이너 하역") == []


def test_fill_skills_stops_after_consecutive_failures():
    jobs = [_job(str(i)) for i in range(6)]
    f = FakeFetcher({})  # 모두 실패 (500)
    assert fill_skills(jobs, {}, f, delay=0, max_fails=3) == 3
    assert len(f.calls) == 3
