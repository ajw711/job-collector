-- 기업 구분 열 (대기업·중견 / IT서비스(SI) / 금융 / 테크·플랫폼 / 외국계). collector/company_type.py 가 채운다.
-- Supabase 대시보드 → SQL Editor에 붙여 넣고 Run. 여러 번 실행해도 안전하다.
alter table public.jobs add column if not exists company_type text not null default '';
create index if not exists jobs_company_type_idx on public.jobs (company_type) where closed_at is null;

-- open_jobs 뷰는 select * 로 만들어 새 열이 자동으로 들어가지 않으므로 다시 만든다
create or replace view public.open_jobs with (security_invoker = true) as
  select * from public.jobs where closed_at is null;
grant select on public.open_jobs to anon, authenticated;
