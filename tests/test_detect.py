"""네트워크 없이 판별 로직만 확인하는 테스트."""
from survey.detect_ats import (
    career_links,
    detect,
    greenhouse_token,
    lever_slug,
    match_ats,
    slug_candidates,
    summary_markdown,
    Result,
)


def test_match_ats_by_host():
    assert match_ats("https://rxc.career.greetinghr.com/o/24962") == "greeting"
    assert match_ats("https://boards.greenhouse.io/sendbird") == "greenhouse"
    assert match_ats("https://jobs.lever.co/acme") == "lever"
    assert match_ats("//acme.ninehire.site/job") == "ninehire"
    assert match_ats("https://acme.notion.site/careers") == "notion"


def test_match_ats_ignores_lookalikes():
    assert match_ats("https://clever.com/jobs") is None
    assert match_ats("https://example.com/?ref=greenhouse.io") is None
    assert match_ats("https://www.wanted.co.kr/") is None  # 원티드 메인은 무시
    assert match_ats("https://www.wanted.co.kr/company/123") == "wanted"


def test_detect_final_url_wins():
    ats, ev, conf = detect("https://acme.career.greetinghr.com/", "<html></html>")
    assert (ats, conf) == ("greeting", "high")


def test_detect_iframe_beats_footer_link():
    html = """
    <iframe src="https://boards.greenhouse.io/embed/job_board?for=acme"></iframe>
    <footer><a href="https://www.wanted.co.kr/company/1">원티드</a></footer>
    """
    ats, ev, conf = detect("https://acme.com/careers", html)
    assert ats == "greenhouse" and conf == "high"
    assert greenhouse_token(ev) == "acme"


def test_detect_url_inside_script_text():
    html = '<script>fetch("https://api.lever.co/v0/postings/acme?mode=json")</script>'
    ats, ev, _ = detect("https://acme.com/jobs", html)
    assert ats == "lever" and lever_slug(ev) == "acme"


def test_broken_ipv6_link_does_not_crash():
    html = '<a href="http://[bad/careers">채용</a><a href="https://x.career.greetinghr.com">Join</a>'
    assert match_ats("http://[bad/careers") is None
    assert career_links(html, "https://acme.com/") == ["https://x.career.greetinghr.com"]
    assert detect("https://acme.com/", html)[0] == "greeting"


def test_detect_none():
    assert detect("https://acme.com/careers", "<a href='/about'>회사소개</a>")[0] is None


def test_career_links_ranking():
    html = """
    <a href="/about">회사소개</a>
    <a href="/careers">채용</a>
    <a href="https://acme.career.greetinghr.com">Join us</a>
    <a href="mailto:hr@acme.com">메일</a>
    """
    links = career_links(html, "https://acme.com/")
    assert links[0] == "https://acme.career.greetinghr.com"
    assert "https://acme.com/careers" in links
    assert all("about" not in l and "mailto" not in l for l in links)


def test_greenhouse_token_variants():
    assert greenhouse_token("https://job-boards.greenhouse.io/moloco/jobs/1") == "moloco"
    assert greenhouse_token("https://boards.greenhouse.io/embed/job_board/js?for=x1") == "x1"
    assert greenhouse_token("https://boards-api.greenhouse.io/v1/boards/abc/jobs") == "abc"


def test_slug_candidates():
    assert slug_candidates({"domain": "sendbird.com", "slugs": ["Sendbird", "sb"]}) == ["sendbird", "sb"]
    assert slug_candidates({"domain": "corp.example.com"}) == []


def test_summary_has_coverage_table():
    rs = [
        Result("A", "AI", "a.com", ats="greeting"),
        Result("B", "AI", "b.com", ats="greeting"),
        Result("C", "게임", "c.com", ats="self_hosted"),
        Result("D", "게임", "d.com", ats="greenhouse", job_count="3"),
    ]
    md = summary_markdown(rs)
    assert "| 그리팅 | 2 | 50% |" in md
    assert "| 2 | Greenhouse | 1 | 75% |" in md
    assert "D(3)" in md


def test_robots_longest_match_wins():
    from urllib import robotparser

    from survey.detect_ats import _longest_match_first

    rp = robotparser.RobotFileParser()
    rp.parse(["User-agent: *", "Disallow: /", "Allow: /appsite/", "Allow: /bbs/appsite/"])
    _longest_match_first(rp)
    assert rp.can_fetch("bot", "https://x.recruiter.co.kr/appsite/company/index")
    assert not rp.can_fetch("bot", "https://x.recruiter.co.kr/app/jobnotice/view")
    rp = robotparser.RobotFileParser()
    rp.parse(["User-agent: *", "Allow: /", "Disallow: /hdcareerAdministrator/"])
    _longest_match_first(rp)
    assert not rp.can_fetch("bot", "https://recruit.hd.com/hdcareerAdministrator/x")
    assert rp.can_fetch("bot", "https://recruit.hd.com/kr")


def test_fetcher_turns_body_read_timeout_into_error():
    """본문을 읽다 끊기는 urllib3 예외도 page.error로 바꿔야 한다 (전체 수집이 멈췄던 버그)."""
    import urllib3
    from survey.detect_ats import Fetcher

    class Raw:
        def read(self, *a, **k):
            raise urllib3.exceptions.ReadTimeoutError(None, None, "Read timed out.")

    class Resp:
        status_code, url, encoding, headers, raw = 200, "https://x.test/a", "utf-8", {"content-type": "application/json"}, Raw()
        def close(self): pass

    class Session:
        def get(self, *a, **k): return Resp()
        def post(self, *a, **k): return Resp()

    f = Fetcher("ua", "ua")
    f.session = Session()
    f._robots["https://x.test"] = None
    assert f.post("https://x.test/a").error == "ReadTimeoutError"
    assert f.get("https://x.test/a").error == "ReadTimeoutError"
