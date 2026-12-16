-- job-collector 저장소 (Supabase Postgres)
-- Supabase 대시보드 → SQL Editor에 이 파일 내용을 붙여 넣고 Run.
-- 여러 번 실행해도 안전하다 (if not exists / or replace).

create extension if not exists pg_trgm;

-- 공고 1건 = 1행. key = '{source}:{site}:{external_id}'
create table if not exists public.jobs (
  key            text primary key,
  source         text not null,             -- greeting / greenhouse / lever
  site           text not null,             -- 채용 사이트 기준 주소 (마감 판정 단위)
  company        text not null,
  external_id    text not null,
  title          text not null,
  url            text not null,
  fields         text[] not null default '{}',  -- 회사가 붙인 직군
  occupations    text[] not null default '{}',  -- 회사가 붙인 직무
  careers        text[] not null default '{}',  -- 신입 / 경력 3년+ / 경력 3년+ (본문)
  employments    text[] not null default '{}',  -- 정규직 / 계약직 / 인턴
  locations      text[] not null default '{}',
  remote         boolean not null default false,
  division       text not null default '',
  korea          boolean not null default true, -- 국내 근무 공고
  open_date      date,
  due_date       date,                          -- null = 상시채용
  first_seen     date not null,
  last_seen      date not null,
  closed_at      date,                          -- null = 진행 중
  job_group      text not null,                 -- 공통 직군 (collector/classify.py)
  job_role       text not null,                 -- 공통 직무
  classified_by  text not null,
  entry_ok       boolean not null default false,
  min_years      smallint,
  synced_at      timestamptz not null default now()
);

create index if not exists jobs_open_idx      on public.jobs (job_group, job_role) where closed_at is null;
create index if not exists jobs_company_idx   on public.jobs (company);
create index if not exists jobs_first_seen_idx on public.jobs (first_seen desc);
create index if not exists jobs_title_trgm    on public.jobs using gin (title gin_trgm_ops);

-- 수집 실행 기록: 사이트별 성공/실패와 공고 수
create table if not exists public.collect_runs (
  run_date     date not null,
  source       text not null,
  site         text not null,
  company      text not null,
  ok           boolean not null,
  job_count    integer not null,
  korea_count  integer not null,
  error        text not null default '',
  synced_at    timestamptz not null default now(),
  primary key (run_date, site)
);

-- 진행 중 공고 (웹사이트·MCP가 주로 읽을 곳)
create or replace view public.open_jobs with (security_invoker = true) as
  select * from public.jobs where closed_at is null;

-- 읽기는 누구나(anon 키), 쓰기는 service_role 키(GitHub Actions)만.
-- 공고 제목·조건·원문 링크만 있는 공개 정보라 공개 읽기로 둔다.
alter table public.jobs enable row level security;
alter table public.collect_runs enable row level security;

drop policy if exists "public read" on public.jobs;
create policy "public read" on public.jobs for select to anon, authenticated using (true);
drop policy if exists "public read" on public.collect_runs;
create policy "public read" on public.collect_runs for select to anon, authenticated using (true);

-- 권한을 명시한다 (프로젝트 생성 때 'Grant API access to new tables automatically'를 껐어도 동작하도록)
grant usage on schema public to anon, authenticated, service_role;
grant select on public.jobs, public.collect_runs, public.open_jobs to anon, authenticated;
grant all on public.jobs, public.collect_runs, public.open_jobs to service_role;

-- RLS에 더해, 공개 역할에서는 쓰기 권한 자체를 뺀다 (Supabase 기본값은 모든 권한을 줌)
revoke insert, update, delete, truncate on public.jobs, public.collect_runs from anon, authenticated;
