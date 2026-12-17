"""Supabase 동기화 테스트 (오프라인). 실제 PostgREST 대상 검증은 README의 방법으로 따로 했다."""
from collector import supabase_sync as ss

REC = {
    "key": "greenhouse:https://boards.greenhouse.io/acme:1", "source": "greenhouse",
    "site": "https://boards.greenhouse.io/acme", "company": "에이크미", "external_id": "1",
    "title": "Backend Engineer", "url": "https://x/1", "fields": ["Eng"], "occupations": [], "careers": ["경력 3년+ (본문)"],
    "employments": [], "locations": ["Seoul"], "remote": False, "division": "", "open_date": "2026-12-01",
    "due_date": "", "first_seen": "2026-12-16", "last_seen": "2026-12-16", "closed_at": "",
    "job_group": "개발", "job_role": "백엔드", "classified_by": "title", "entry_ok": False, "min_years": 3,
    "korea": True, "workspace": "버려지는 필드",
}


def test_job_row_maps_columns_and_empty_dates():
    row = ss.job_row(REC)
    assert set(row) == set(ss.JOB_COLUMNS)  # 스키마에 없는 필드는 보내지 않음
    assert row["due_date"] is None and row["closed_at"] is None and row["open_date"] == "2026-12-01"


def test_job_row_defaults_korea_for_old_records():
    assert ss.job_row({k: v for k, v in REC.items() if k != "korea"})["korea"] is True


def test_pg_quote():
    assert ss.pg_quote('a,b:"c"') == '"a,b:\\"c\\""'


def test_url_with_or_without_rest_path():
    for url in ("https://p.supabase.co", "https://p.supabase.co/", "https://p.supabase.co/rest/v1/", " https://p.supabase.co/rest/v1 "):
        assert ss.Supabase(url, "sb_secret_x").base == "https://p.supabase.co/rest/v1"


def test_auth_headers():
    assert "Authorization" not in ss.Supabase("https://p.supabase.co", "sb_secret_abc").session.headers
    db = ss.Supabase("https://p.supabase.co/", "eyJhbGciOi.x.y")
    assert db.session.headers["Authorization"] == "Bearer eyJhbGciOi.x.y" and db.base == "https://p.supabase.co/rest/v1"


class FakeDB:
    def __init__(self, existing):
        self.existing, self.calls = set(existing), []

    def upsert(self, table, rows, conflict):
        self.calls.append(("upsert", table, len(rows), conflict))

    def keys(self, table):
        return self.existing

    def delete_keys(self, table, keys):
        self.calls.append(("delete", table, sorted(keys)))


def test_sync_mirrors_state():
    db = FakeDB({REC["key"], "old:gone:1"})
    status = {"run_date": "2026-12-16", "sites": [{"source": "lever", "site": "s", "company": "c", "ok": False, "count": 0, "error": "404"}]}
    assert ss.sync(db, [REC], status) == {"upserted": 1, "deleted": 1, "runs": 1}
    assert db.calls == [
        ("upsert", "jobs", 1, "key"),
        ("delete", "jobs", ["old:gone:1"]),
        ("upsert", "collect_runs", 1, "run_date,site"),
    ]


def test_main_skips_without_secrets(monkeypatch, tmp_path):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SECRET_KEY", raising=False)
    assert ss.main(["--data", str(tmp_path)]) == 0  # 시크릿이 없으면 아무것도 안 하고 성공


def test_sync_drops_company_type_when_column_missing():
    class NoColumnDB(FakeDB):
        def upsert(self, table, rows, conflict):
            if table == "jobs" and "company_type" in rows[0]:
                raise ss.SyncError("upsert jobs: HTTP 400 {\"code\":\"PGRST204\",\"message\":\"Could not find the 'company_type' column\"}")
            super().upsert(table, rows, conflict)

    db = NoColumnDB({REC["key"]})
    assert ss.sync(db, [REC], None)["upserted"] == 1
    assert db.calls == [("upsert", "jobs", 1, "key")]


def test_sync_drops_each_missing_column_in_turn():
    class OldDB(FakeDB):
        def upsert(self, table, rows, conflict):
            for col in ("skills", "skills_pref"):  # 하나씩 차례로 알려 준다
                if table == "jobs" and col in rows[0]:
                    raise ss.SyncError(f"upsert jobs: HTTP 400 Could not find the '{col}' column")
            super().upsert(table, rows, conflict)

    db = OldDB({REC["key"]})
    assert ss.sync(db, [REC], None)["upserted"] == 1
    assert db.calls == [("upsert", "jobs", 1, "key")]
