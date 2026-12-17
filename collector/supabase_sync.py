"""data/jobs.json 을 Supabase(Postgres)에 그대로 옮긴다.

- jobs 테이블은 jobs.json 의 거울이다: 새 공고는 추가, 바뀐 공고는 갱신, jobs.json 에서 빠진 공고는 삭제.
- collect_runs 테이블에 이번 실행의 사이트별 결과(data/status.json)를 남긴다.
- Supabase REST API(PostgREST)를 requests로 직접 부른다. 추가 라이브러리 없음.

환경 변수 (GitHub Actions secrets):
  SUPABASE_URL         https://<프로젝트>.supabase.co
  SUPABASE_SECRET_KEY  secret 키(sb_secret_…) 또는 예전 service_role 키. 쓰기 권한이 있는 키.

실행: python -m collector.supabase_sync --data data
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import requests

BATCH = 500
DELETE_BATCH = 100
TIMEOUT = 60

JOB_COLUMNS = (
    "key", "source", "site", "company", "external_id", "title", "url",
    "fields", "occupations", "careers", "employments", "locations", "remote", "division", "korea",
    "open_date", "due_date", "first_seen", "last_seen", "closed_at",
    "job_group", "job_role", "classified_by", "entry_ok", "min_years", "company_type",
    "skills", "skills_pref",
)
# 나중에 추가한 열. Supabase에 아직 없으면(마이그레이션 전) 이 열만 빼고 동기화한다
OPTIONAL_COLUMNS = ("company_type", "skills", "skills_pref")
DATE_COLUMNS = ("open_date", "due_date", "closed_at")  # 빈 문자열 → null


class SyncError(Exception):
    pass


def job_row(rec: dict) -> dict:
    row = {c: rec.get(c) for c in JOB_COLUMNS}
    for c in DATE_COLUMNS:
        row[c] = row[c] or None
    row["korea"] = rec.get("korea", True)
    row["division"] = row["division"] or ""
    row["company_type"] = row["company_type"] or ""
    return row


def run_rows(status: dict) -> list[dict]:
    return [
        {
            "run_date": status["run_date"],
            "source": s.get("source", "greeting"),
            "site": s["site"],
            "company": s["company"],
            "ok": s["ok"],
            "job_count": s["count"],
            "korea_count": s.get("korea_count", s["count"]),
            "error": s.get("error", ""),
        }
        for s in status["sites"]
    ]


def chunks(items: list, size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def pg_quote(value: str) -> str:
    """PostgREST in.(…) 목록 안의 값. 따옴표로 감싸 쉼표·콜론·괄호가 있어도 안전하게."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


class Supabase:
    def __init__(self, url: str, key: str, session: requests.Session | None = None) -> None:
        # 'https://x.supabase.co' 와 'https://x.supabase.co/rest/v1/' 둘 다 받는다
        root = url.strip().rstrip("/").removesuffix("/rest/v1").rstrip("/")
        self.base = root + "/rest/v1"
        self.session = session or requests.Session()
        self.session.headers.update({"apikey": key, "Content-Type": "application/json"})
        if key.startswith("eyJ"):  # 예전 JWT 키는 Authorization 헤더도 필요
            self.session.headers["Authorization"] = f"Bearer {key}"

    def _check(self, r: requests.Response, what: str) -> requests.Response:
        if r.status_code >= 300:
            raise SyncError(f"{what}: HTTP {r.status_code} {r.text[:300]}")
        return r

    def upsert(self, table: str, rows: list[dict], conflict: str) -> None:
        for part in chunks(rows, BATCH):
            r = self.session.post(
                f"{self.base}/{table}",
                params={"on_conflict": conflict},
                headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
                data=json.dumps(part, ensure_ascii=False).encode("utf-8"),
                timeout=TIMEOUT,
            )
            self._check(r, f"upsert {table}")

    def keys(self, table: str) -> set[str]:
        out: set[str] = set()
        offset = 0
        while True:
            r = self.session.get(
                f"{self.base}/{table}",
                params={"select": "key", "order": "key", "offset": offset, "limit": 1000},
                timeout=TIMEOUT,
            )
            page = self._check(r, f"read {table}").json()
            out.update(row["key"] for row in page)
            if len(page) < 1000:
                return out
            offset += len(page)

    def delete_keys(self, table: str, keys: list[str]) -> None:
        for part in chunks(sorted(keys), DELETE_BATCH):
            r = self.session.delete(
                f"{self.base}/{table}",
                params={"key": f"in.({','.join(pg_quote(k) for k in part)})"},
                headers={"Prefer": "return=minimal"},
                timeout=TIMEOUT,
            )
            self._check(r, f"delete {table}")


def sync(db: Supabase, records: list[dict], status: dict | None) -> dict[str, int]:
    rows = [job_row(r) for r in records]
    dropped: list[str] = []
    while True:  # PostgREST는 없는 열을 한 번에 하나씩 알려 준다
        try:
            db.upsert("jobs", rows, "key")
            break
        except SyncError as e:
            missing = [c for c in OPTIONAL_COLUMNS if f"'{c}'" in str(e) and c not in dropped]
            if not missing:
                raise
            dropped += missing
            rows = [{k: v for k, v in r.items() if k not in dropped} for r in rows]
    if dropped:
        print(f"::warning title=Supabase 열 없음::{', '.join(dropped)} 열이 없어 빼고 동기화함. "
              "supabase/migrations 의 SQL을 실행하세요")
    stale = db.keys("jobs") - {r["key"] for r in rows}
    if stale:
        db.delete_keys("jobs", list(stale))
    runs = run_rows(status) if status else []
    if runs:
        db.upsert("collect_runs", runs, "run_date,site")
    return {"upserted": len(rows), "deleted": len(stale), "runs": len(runs)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="data/ → Supabase 동기화")
    ap.add_argument("--data", default="data")
    args = ap.parse_args(argv)

    url, key = os.environ.get("SUPABASE_URL", ""), os.environ.get("SUPABASE_SECRET_KEY", "")
    if not url or not key:
        print("SUPABASE_URL / SUPABASE_SECRET_KEY 가 없어 동기화를 건너뜀", file=sys.stderr)
        return 0
    data = Path(args.data)
    records = json.loads((data / "jobs.json").read_text(encoding="utf-8"))
    status_path = data / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else None
    try:
        result = sync(Supabase(url, key), records, status)
    except (SyncError, requests.RequestException) as e:
        print(f"::warning title=Supabase 동기화 실패::{e}")  # Actions 실행 화면에 경고로 보이게
        raise
    print(f"supabase: {result}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
