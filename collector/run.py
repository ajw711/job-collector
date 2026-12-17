"""매일 수집 실행기.

sources.yaml 의 사이트에서 공고를 모아 data/ 에 저장한다.
- data/jobs.json   전체 상태 (처음 본 날, 마지막 본 날, 마감일 포함). 다음 실행 때 비교 기준
- data/jobs.csv    진행 중 공고만, 엑셀로 보기 좋게
- data/REPORT.md   오늘 새로 뜬 공고, 마감된 공고, 실패한 사이트

마감 처리 규칙: 사이트를 '정상적으로' 읽었는데 공고가 없어졌을 때만 마감으로 본다.
접속에 실패한 사이트의 공고는 건드리지 않는다 (일시 장애로 공고가 다 사라지는 것 방지).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from collector import greenhouse, greeting, lever, ninehire, portals
from collector.ats_common import SourceError
from collector.models import Job
from collector.classify import classify
from collector.company_type import TYPES, company_type
from survey.detect_ats import Fetcher

USER_AGENT = "job-collector/0.1 (+https://github.com/ajw711/job-collector)"
UA_TOKEN = "job-collector"
KEEP_CLOSED_DAYS = 90  # 마감 공고를 기록에 남겨 두는 기간
CLOSE_AFTER_MISSED_DAYS = 2  # 정상 수집한 날 연속 이만큼 안 보여야 마감 처리 (일시적 누락으로 마감되지 않게)
# 기술 태그용 상세 페이지는 모든 사이트 수집이 끝난 뒤 한 줄로 천천히 읽는다.
# (사이트별로 동시에 읽었더니 그리팅이 403으로 막아 다른 회사 목록까지 못 읽었다)
SKILL_FETCH_LIMIT = 300  # 하루에 읽는 상세 페이지 최대 수 (나머지는 다음 날)
SKILL_FETCH_DELAY = 1.5
SKILL_FETCH_MAX_FAILS = 3  # 연달아 이만큼 못 읽으면 막힌 것으로 보고 오늘은 그만
DETAIL_SKILLS = {  # 목록에 본문이 없는 수집기: 상세 페이지 주소, 상세 페이지 → 기술 태그
    "greeting": (lambda j: f"{j.site}/ko/o/{j.external_id}", greeting.skills_from_detail),
    "ninehire": (lambda j: j.url, ninehire.skills_from_detail),
}
LIST_FIELDS = ("fields", "occupations", "careers", "employments", "locations", "skills", "skills_pref")


def today_kst() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()


def load_state(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {r["key"]: r for r in json.loads(path.read_text(encoding="utf-8"))}


def merge(prev: dict[str, dict], fetched: list[Job], ok_sites: set[str], today: str,
          known_sites: set[str] | None = None) -> dict[str, dict]:
    """known_sites: sources.yaml 에 있는 사이트. 목록에서 뺀 사이트의 공고는 정리한다 (None이면 검사 안 함)."""
    state: dict[str, dict] = {}
    for job in fetched:
        old = prev.get(job.key)
        rec = asdict(job) | {
            "key": job.key,
            "first_seen": old["first_seen"] if old else today,
            "last_seen": today,
            "closed_at": "",
            "missed_days": 0,
            "last_missed": "",
        }
        state[job.key] = rec
    cutoff = (date.fromisoformat(today) - timedelta(days=KEEP_CLOSED_DAYS)).isoformat()
    for key, old in prev.items():
        if key in state or (known_sites is not None and old["site"] not in known_sites):
            continue
        rec = dict(old)
        if old["site"] in ok_sites and not old.get("closed_at") and old.get("last_missed") != today:
            # 정상 수집했는데 안 보임. 하루에 한 번만 센다 (같은 날 여러 번 돌아도 1일)
            rec["missed_days"] = old.get("missed_days", 0) + 1
            rec["last_missed"] = today
            if rec["missed_days"] >= CLOSE_AFTER_MISSED_DAYS:
                rec["closed_at"] = today
        if rec.get("closed_at") and rec["closed_at"] < cutoff:
            continue  # 오래된 마감 공고는 정리
        state[key] = rec
    return state


def add_classification(state: dict[str, dict], site_types: dict[str, str] | None = None) -> None:
    """모든 공고에 공통 직무 분류와 기업 구분을 다시 매긴다. 규칙을 고치면 과거 공고에도 바로 반영된다.
    site_types: 사이트 → sources.yaml 에 적은 기업 구분(type)"""
    for rec in state.values():
        rec.update(asdict(classify(rec)))
        rec["company_type"] = company_type(rec["source"], rec["company"], (site_types or {}).get(rec["site"], ""))


def write_outputs(state: dict[str, dict], prev: dict[str, dict], status: list[dict], out: Path, today: str,
                  site_types: dict[str, str] | None = None) -> None:
    out.mkdir(parents=True, exist_ok=True)
    add_classification(state, site_types)
    for rec in state.values():
        rec.setdefault("korea", True)  # korea 필드가 생기기 전 기록 (그리팅, 전부 국내)
    records = sorted(state.values(), key=lambda r: (r["company"], r["title"]))
    (out / "jobs.json").write_text(json.dumps(records, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    open_jobs = [r for r in records if not r["closed_at"]]
    cols = ["company", "company_type", "title", "korea", "job_group", "job_role", "entry_ok", "min_years", "careers", "employments",
            "locations", "skills", "skills_pref", "remote", "open_date", "due_date", "first_seen", "url", "fields",
            "occupations", "source"]
    with (out / "jobs.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in open_jobs:
            w.writerow([" / ".join(r.get(c) or []) if c in LIST_FIELDS else r[c] for c in cols])

    new = [r for r in open_jobs if r["key"] not in prev]
    closed = [r for r in records if r["closed_at"] == today]
    failed = [s for s in status if not s["ok"]]
    korea_jobs = [r for r in open_jobs if r["korea"]]
    lines = [
        f"# 수집 리포트 ({today})",
        "",
        f"- 진행 중 공고: **{len(open_jobs)}건** (국내 {len(korea_jobs)} · 해외 {len(open_jobs) - len(korea_jobs)})"
        f" / 회사 {len({r['company'] for r in open_jobs})}곳",
        f"- 오늘 새로 뜬 공고: **{len(new)}건**",
        f"- 오늘 마감된 공고: {len(closed)}건 (어제·오늘 연속으로 안 보인 공고)",
        f"- 마감 대기: {sum(1 for r in open_jobs if r.get('missed_days'))}건 (오늘 처음 안 보임, 내일도 없으면 마감)",
        f"- 수집 실패 사이트: {len(failed)}곳",
        "",
    ]
    if prev:  # 첫 실행이면 전부 '새 공고'라 목록은 생략
        lines += ["## 새로 뜬 공고", ""]
        lines += [
            f"- {'' if r['korea'] else '🌏 '}**{r['company']}** [{r['title']}]({r['url']}) · {r['job_role']} · {' / '.join(r['careers'])} · {' / '.join(r['locations'])}"
            for r in new
        ] or ["- 없음"]
        lines += ["", "## 마감된 공고", ""]
        lines += [f"- {r['company']} {r['title']}" for r in closed] or ["- 없음"]
    lines += ["", "## 직무별 공고 수 (국내 근무만)", "", "| 직군 | 직무 | 공고 | 신입 가능 |", "|---|---|---:|---:|"]
    roles: dict[tuple[str, str], list[dict]] = {}
    for r in korea_jobs:
        roles.setdefault((r["job_group"], r["job_role"]), []).append(r)
    for (g, role), rs in sorted(roles.items(), key=lambda kv: (kv[0][0] == "기타", kv[0][0], -len(kv[1]))):
        lines.append(f"| {g} | {role} | {len(rs)} | {sum(r['entry_ok'] for r in rs)} |")
    lines += ["", "## 사이트별 현황", "", "| 회사 | 출처 | 공고 수 | 국내 | 상태 |", "|---|---|---:|---:|---|"]
    for s in sorted(status, key=lambda s: (-s["count"], s["company"])):
        lines.append(f"| [{s['company']}]({s['site']}) | {s['source']} | {s['count']} | {s['korea_count']} | {'정상' if s['ok'] else '실패: ' + s['error']} |")
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_sources(config: dict) -> list[dict]:
    """sources.yaml 을 (source, company, site, id) 목록으로 펼친다. site는 마감 판정 기준이 된다."""
    out = []
    for s in config.get("greeting") or []:
        out.append({"source": "greeting", "company": s["company"], "site": s["site"].rstrip("/"), "id": s["site"].rstrip("/"),
                    "list_page": s.get("list_page")})
    for s in config.get("greenhouse") or []:
        out.append({"source": "greenhouse", "company": s["company"], "site": f"https://boards.greenhouse.io/{s['token']}", "id": s["token"]})
    for s in config.get("ninehire") or []:
        site = s["site"].rstrip("/")
        out.append({"source": "ninehire", "company": s["company"], "site": site, "id": site, "list_path": s.get("list_path", "/")})
    for s in config.get("lever") or []:
        out.append({"source": "lever", "company": s["company"], "site": f"https://jobs.lever.co/{s['slug']}", "id": s["slug"]})
    for s in config.get("portal") or []:
        out.append({"source": "portal", "company": s["company"], "site": s["site"].rstrip("/"), "id": s["kind"],
                    "skip_companies": s.get("skip_companies") or [], "group": bool(s.get("group"))})
    types = {}
    for kind in ("greeting", "greenhouse", "ninehire", "lever", "portal"):
        for s in config.get(kind) or []:
            if s.get("type"):
                if s["type"] not in TYPES:
                    raise ValueError(f"sources.yaml: {s['company']}의 type '{s['type']}'은 {TYPES} 중 하나여야 함")
                types[s["company"]] = s["type"]
    for s in out:
        if s["company"] in types:
            s["type"] = types[s["company"]]
    return out


def collect_one(s: dict, fetcher, st: dict, known: dict[str, dict] | None = None) -> list[Job]:
    """known: 이 사이트의 진행 중 공고 (주소 → 지난 기록). 상세 페이지를 하나씩 읽는 수집기가 다시 읽기를 줄이는 데 쓴다."""
    if s["source"] == "greeting":
        jobs, st["workspace"] = greeting.collect(s["id"], s["company"], fetcher, s.get("list_page"), known)
        return jobs
    if s["source"] == "greenhouse":
        return greenhouse.collect(s["id"], s["company"], fetcher)
    if s["source"] == "ninehire":
        jobs, _ = ninehire.collect(s["id"], s["company"], fetcher, s.get("list_path") or "/", known)
        return jobs
    if s["source"] == "lever":
        return lever.collect(s["id"], s["company"], fetcher)
    if s["source"] == "portal":
        return portals.collect(s["id"], s["site"], fetcher, s.get("skip_companies") or (), company=s["company"],
                               group=s.get("group", False))
    raise SourceError(f"모르는 소스: {s['source']}")


def fill_skills(jobs: list[Job], prev: dict[str, dict], fetcher, limit: int = SKILL_FETCH_LIMIT,
                delay: float = SKILL_FETCH_DELAY, max_fails: int = SKILL_FETCH_MAX_FAILS) -> int:
    """기술 태그가 없는 공고를 채운다. 읽은 상세 페이지 수를 돌려준다.

    지난 기록에 태그가 있으면 그대로 쓰고, 없으면 상세 페이지를 읽는다 (처음 보는 공고만, 하루 limit 건까지).
    상세 페이지를 못 읽어도 사이트를 실패로 보지 않는다. 태그는 None으로 남고 다음 날 다시 시도한다.
    """
    fetched = fails = 0
    for job in jobs:
        if job.skills is not None:
            continue
        old = prev.get(job.key) or {}
        if old.get("skills") is not None:
            job.skills, job.skills_pref = old["skills"], old.get("skills_pref") or []
            continue
        how = DETAIL_SKILLS.get(job.source)
        if not how or fetched >= limit or fails >= max_fails:
            continue
        url, parse = how
        if fetched:
            time.sleep(delay)
        fetched += 1
        page = fetcher.get(url(job))
        if not page.ok:
            fails += page.status != 404  # 내려간 공고는 막힌 것이 아니다
            continue
        fails = 0
        try:
            found = parse(page.html)
        except Exception:  # 상세 페이지 구조가 달라도 수집은 계속
            found = None
        if found:
            job.skills, job.skills_pref = found
    return fetched


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="채용공고 수집")
    ap.add_argument("--sources", default="sources.yaml")
    ap.add_argument("--out", default="data")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--only", help="회사 이름에 이 문자열이 들어간 곳만 (디버깅용)")
    args = ap.parse_args(argv)

    config = yaml.safe_load(Path(args.sources).read_text(encoding="utf-8"))
    sites = load_sources(config)
    if args.only:
        sites = [s for s in sites if args.only in s["company"]]
    fetcher = Fetcher(USER_AGENT, UA_TOKEN)
    today = today_kst()
    out = Path(args.out)
    prev = load_state(out / "jobs.json")
    open_by_site: dict[str, dict[str, dict]] = {}
    for r in prev.values():
        if not r.get("closed_at"):
            open_by_site.setdefault(r["site"], {})[r["url"]] = r

    def run(s: dict) -> tuple[dict, list[Job]]:
        st = {"source": s["source"], "company": s["company"], "site": s["site"], "ok": True, "error": "", "workspace": ""}
        try:
            jobs = collect_one(s, fetcher, st, open_by_site.get(s["site"]))
        except (greeting.NotGreetingSite, ninehire.NinehireError, SourceError) as e:
            jobs, st["ok"], st["error"] = [], False, str(e)
        except Exception as e:  # 한 사이트의 예상 못 한 오류가 전체 수집을 멈추지 않게
            jobs, st["ok"], st["error"] = [], False, f"{type(e).__name__}: {e}"[:200]
        st["count"] = len(jobs)
        st["korea_count"] = sum(j.korea for j in jobs)
        print(f"{'ok' if st['ok'] else 'FAIL':>4} {st['count']:>4}  {s['source']:<10} {s['company']}  {st['error']}",
              file=sys.stderr, flush=True)
        return st, jobs

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(run, sites))
    status = [st for st, _ in results]
    fetched = [j for _, jobs in results for j in jobs]
    skill_pages = fill_skills(fetched, prev, fetcher)
    print(f"skills: 상세 페이지 {skill_pages}건 읽음", file=sys.stderr)
    ok_sites = {st["site"] for st in status if st["ok"]}

    known = None if args.only else {s["site"] for s in sites}  # --only 때는 다른 사이트를 지우지 않는다
    state = merge(prev, fetched, ok_sites, today, known)
    write_outputs(state, prev, status, out, today, {s["site"]: s["type"] for s in sites if s.get("type")})
    (out / "status.json").write_text(
        json.dumps({"run_date": today, "skill_pages": skill_pages, "sites": status}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"done: {len(fetched)} jobs from {len(ok_sites)}/{len(sites)} sites", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
