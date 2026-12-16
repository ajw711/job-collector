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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from collector import greeting
from collector.classify import classify
from survey.detect_ats import Fetcher

USER_AGENT = "job-collector/0.1 (+https://github.com/ajw711/job-collector)"
UA_TOKEN = "job-collector"
KEEP_CLOSED_DAYS = 90
LIST_FIELDS = ("fields", "occupations", "careers", "employments", "locations")


def today_kst() -> str:
    return datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()


def load_state(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    return {r["key"]: r for r in json.loads(path.read_text(encoding="utf-8"))}


def merge(prev: dict[str, dict], fetched: list[greeting.Job], ok_sites: set[str], today: str) -> dict[str, dict]:
    state: dict[str, dict] = {}
    for job in fetched:
        old = prev.get(job.key)
        rec = asdict(job) | {
            "key": job.key,
            "first_seen": old["first_seen"] if old else today,
            "last_seen": today,
            "closed_at": "",
        }
        state[job.key] = rec
    cutoff = (date.fromisoformat(today) - timedelta(days=KEEP_CLOSED_DAYS)).isoformat()
    for key, old in prev.items():
        if key in state:
            continue
        rec = dict(old)
        if old["site"] in ok_sites and not old.get("closed_at"):
            rec["closed_at"] = today  # 정상 수집했는데 사라짐 → 마감
        if rec.get("closed_at") and rec["closed_at"] < cutoff:
            continue  # 오래된 마감 공고는 정리
        state[key] = rec
    return state


def add_classification(state: dict[str, dict]) -> None:
    """모든 공고에 공통 직무 분류를 다시 매긴다. 규칙을 고치면 과거 공고에도 바로 반영된다."""
    for rec in state.values():
        rec.update(asdict(classify(rec)))


def write_outputs(state: dict[str, dict], prev: dict[str, dict], status: list[dict], out: Path, today: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    add_classification(state)
    records = sorted(state.values(), key=lambda r: (r["company"], r["title"]))
    (out / "jobs.json").write_text(json.dumps(records, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    open_jobs = [r for r in records if not r["closed_at"]]
    cols = ["company", "title", "job_group", "job_role", "entry_ok", "min_years", "careers", "employments",
            "locations", "remote", "open_date", "due_date", "first_seen", "url", "fields", "occupations"]
    with (out / "jobs.csv").open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for r in open_jobs:
            w.writerow([" / ".join(r[c]) if c in LIST_FIELDS else r[c] for c in cols])

    new = [r for r in open_jobs if r["key"] not in prev]
    closed = [r for r in records if r["closed_at"] == today]
    failed = [s for s in status if not s["ok"]]
    lines = [
        f"# 수집 리포트 ({today})",
        "",
        f"- 진행 중 공고: **{len(open_jobs)}건** / 회사 {len({r['company'] for r in open_jobs})}곳",
        f"- 오늘 새로 뜬 공고: **{len(new)}건**",
        f"- 오늘 마감된 공고: {len(closed)}건",
        f"- 수집 실패 사이트: {len(failed)}곳",
        "",
    ]
    if prev:  # 첫 실행이면 전부 '새 공고'라 목록은 생략
        lines += ["## 새로 뜬 공고", ""]
        lines += [
            f"- **{r['company']}** [{r['title']}]({r['url']}) · {r['job_role']} · {' / '.join(r['careers'])} · {' / '.join(r['locations'])}"
            for r in new
        ] or ["- 없음"]
        lines += ["", "## 마감된 공고", ""]
        lines += [f"- {r['company']} {r['title']}" for r in closed] or ["- 없음"]
    lines += ["", "## 직무별 공고 수", "", "| 직군 | 직무 | 공고 | 신입 가능 |", "|---|---|---:|---:|"]
    roles: dict[tuple[str, str], list[dict]] = {}
    for r in open_jobs:
        roles.setdefault((r["job_group"], r["job_role"]), []).append(r)
    for (g, role), rs in sorted(roles.items(), key=lambda kv: (kv[0][0] == "기타", kv[0][0], -len(kv[1]))):
        lines.append(f"| {g} | {role} | {len(rs)} | {sum(r['entry_ok'] for r in rs)} |")
    lines += ["", "## 사이트별 현황", "", "| 회사 | 공고 수 | 상태 |", "|---|---:|---|"]
    for s in sorted(status, key=lambda s: (-s["count"], s["company"])):
        lines.append(f"| [{s['company']}]({s['site']}) | {s['count']} | {'정상' if s['ok'] else '실패: ' + s['error']} |")
    (out / "REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="채용공고 수집")
    ap.add_argument("--sources", default="sources.yaml")
    ap.add_argument("--out", default="data")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--only", help="회사 이름에 이 문자열이 들어간 곳만 (디버깅용)")
    args = ap.parse_args(argv)

    sites = yaml.safe_load(Path(args.sources).read_text(encoding="utf-8"))["greeting"]
    if args.only:
        sites = [s for s in sites if args.only in s["company"]]
    fetcher = Fetcher(USER_AGENT, UA_TOKEN)
    today = today_kst()

    def run(s: dict) -> tuple[dict, list[greeting.Job]]:
        site = s["site"].rstrip("/")
        try:
            jobs, workspace = greeting.collect(site, s["company"], fetcher)
            st = {"company": s["company"], "site": site, "ok": True, "count": len(jobs), "error": "", "workspace": workspace}
        except greeting.NotGreetingSite as e:
            jobs, st = [], {"company": s["company"], "site": site, "ok": False, "count": 0, "error": str(e), "workspace": ""}
        print(f"{'ok' if st['ok'] else 'FAIL':>4} {st['count']:>4}  {s['company']}  {st['error']}", file=sys.stderr, flush=True)
        return st, jobs

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(run, sites))
    status = [st for st, _ in results]
    fetched = [j for _, jobs in results for j in jobs]
    ok_sites = {st["site"] for st in status if st["ok"]}

    out = Path(args.out)
    prev = load_state(out / "jobs.json")
    state = merge(prev, fetched, ok_sites, today)
    write_outputs(state, prev, status, out, today)
    print(f"done: {len(fetched)} jobs from {len(ok_sites)}/{len(sites)} sites", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
