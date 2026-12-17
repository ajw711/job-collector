-- 기술 태그 열. 공고 본문에서 정해 둔 기술 이름만 뽑아 넣는다 (본문은 저장하지 않음). collector/skills.py 가 채운다.
-- skills: 주요 업무·자격 요건에 나온 기술 / skills_pref: 우대 사항에만 나온 기술. null = 아직 본문을 못 읽음
-- Supabase 대시보드 → SQL Editor에 붙여 넣고 Run. 여러 번 실행해도 안전하다.
alter table public.jobs add column if not exists skills text[];
alter table public.jobs add column if not exists skills_pref text[];
create index if not exists jobs_skills_idx on public.jobs using gin (skills);
create index if not exists jobs_skills_pref_idx on public.jobs using gin (skills_pref);

-- open_jobs 뷰는 select * 로 만들어 새 열이 자동으로 들어가지 않으므로 다시 만든다
create or replace view public.open_jobs with (security_invoker = true) as
  select * from public.jobs where closed_at is null;
grant select on public.open_jobs to anon, authenticated;
