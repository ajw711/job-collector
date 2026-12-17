import { cacheLife, cacheTag } from "next/cache";
import { supabase } from "./supabase";

export const PAGE_SIZE = 40;
export const CLOSED_VISIBLE_DAYS = 7; // 마감 뒤 이 기간 동안은 '마감' 표시로 목록 끝에 남긴다
/** 기업 구분 (collector/company_type.py 와 같은 이름, 표시 순서) */
export const COMPANY_TYPES = ["대기업·중견", "IT서비스(SI)", "금융", "테크·플랫폼", "외국계"] as const;

export type Job = {
  key: string;
  company: string;
  title: string;
  url: string;
  job_group: string;
  job_role: string;
  careers: string[];
  employments: string[];
  locations: string[];
  remote: boolean;
  korea: boolean;
  entry_ok: boolean;
  min_years: number | null;
  open_date: string | null;
  due_date: string | null;
  first_seen: string;
  closed_at: string | null;
  source: string;
  company_type: string;
  skills: string[] | null; // 본문의 주요 업무·자격 요건에 나온 기술. null = 아직 본문을 못 읽음
  skills_pref: string[] | null; // 우대 사항에만 나온 기술
};

const JOB_COLUMNS =
  "key,company,title,url,job_group,job_role,careers,employments,locations,remote,korea,entry_ok,min_years,open_date,due_date,first_seen,closed_at,source,company_type,skills,skills_pref";
export const MAX_SKILLS = 5;
/** 기술 이름으로 쓸 수 있는 문자 (collector/skills.py 의 이름들: C++, C#, Node.js, CI/CD, Vector DB …) */
const SKILL_NAME = /^[\p{L}\p{N} .+#/-]{1,30}$/u;
export const cleanSkills = (v: string[]) =>
  [...new Set(v.map((s) => s.trim()).filter((s) => SKILL_NAME.test(s)))].slice(0, MAX_SKILLS);

export type Filters = {
  q: string;
  group: string;
  role: string;
  company: string;
  ctype: string;
  skills: string[];
  level: "" | "entry" | "le3" | "le5";
  emp: string;
  overseas: boolean;
  sort: "new" | "due";
  hideClosed: boolean;
  page: number;
};

type RawParams = { [key: string]: string | string[] | undefined };

const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";
const all = (v: string | string[] | undefined) => (Array.isArray(v) ? v : v ? [v] : []);

export function parseFilters(sp: RawParams): Filters {
  const level = one(sp.level);
  const page = Number.parseInt(one(sp.page), 10);
  return {
    q: one(sp.q).trim().slice(0, 50),
    group: one(sp.group),
    role: one(sp.role),
    company: one(sp.company),
    ctype: (COMPANY_TYPES as readonly string[]).includes(one(sp.ctype)) ? one(sp.ctype) : "",
    skills: cleanSkills(all(sp.skill)),
    level: level === "entry" || level === "le3" || level === "le5" ? level : "",
    emp: one(sp.emp),
    overseas: one(sp.overseas) === "1",
    sort: one(sp.sort) === "due" ? "due" : "new",
    hideClosed: one(sp.closed) === "hide",
    page: Number.isFinite(page) && page > 0 ? Math.min(page, 200) : 1,
  };
}

/** 필터를 URL 쿼리로. 기본값은 빼서 링크를 짧게 */
export function toQuery(f: Filters, patch: Partial<Filters> = {}): string {
  const m = { ...f, ...patch };
  const p = new URLSearchParams();
  if (m.q) p.set("q", m.q);
  if (m.group) p.set("group", m.group);
  if (m.role) p.set("role", m.role);
  if (m.company) p.set("company", m.company);
  if (m.ctype) p.set("ctype", m.ctype);
  for (const s of m.skills) p.append("skill", s);
  if (m.level) p.set("level", m.level);
  if (m.emp) p.set("emp", m.emp);
  if (m.overseas) p.set("overseas", "1");
  if (m.sort !== "new") p.set("sort", m.sort);
  if (m.hideClosed) p.set("closed", "hide");
  if (m.page > 1) p.set("page", String(m.page));
  const s = p.toString();
  return s ? `?${s}` : "";
}

/** 사이트와 MCP가 함께 쓰는 공고 조회 조건 */
export type JobQuery = {
  q?: string;
  group?: string;
  role?: string;
  company?: string;
  companyType?: string;
  skills?: string[]; // 이 기술이 모두 나오는 공고 (필수·우대 어느 쪽이든)
  emp?: string;
  entryOnly?: boolean;
  maxYears?: number; // 요구 최소 연차가 이 값 이하 (신입 가능 = 0)
  overseas?: boolean; // 해외 근무 공고 포함
  newSince?: string; // 이 날짜(YYYY-MM-DD) 이후 처음 수집된 공고만
  sort?: "new" | "due";
  closedSince?: string; // 이 날짜 이후 마감된 공고도 포함 (목록 끝에, 마감 표시)
  limit: number;
  offset: number;
};

export async function queryJobs(o: JobQuery): Promise<{ jobs: Job[]; total: number }> {
  "use cache";
  cacheLife("minutes"); // 새 수집 결과가 몇 분 안에 보이게 (데이터는 하루 몇 번만 바뀜)
  cacheTag("jobs");

  let q = supabase.from("jobs").select(JOB_COLUMNS, { count: "exact" });
  q = o.closedSince ? q.or(`closed_at.is.null,closed_at.gte.${o.closedSince}`) : q.is("closed_at", null);
  if (!o.overseas) q = q.eq("korea", true);
  if (o.group) q = q.eq("job_group", o.group);
  if (o.role) q = q.eq("job_role", o.role);
  if (o.company) q = q.eq("company", o.company);
  if (o.companyType) q = q.eq("company_type", o.companyType);
  if (o.emp) q = q.contains("employments", [o.emp]);
  // 배열 값을 따옴표로 감싸야 'Vector DB'처럼 공백이 있는 이름도 그대로 간다 (이름은 cleanSkills로 거른 값)
  if (o.skills?.length) q = q.filter("skills_all", "cs", `{${o.skills.map((s) => `"${s}"`).join(",")}}`);
  // 신입 가능 공고는 min_years = 0 으로 저장돼 있다
  if (o.entryOnly) q = q.eq("entry_ok", true);
  if (o.maxYears !== undefined) q = q.lte("min_years", o.maxYears);
  if (o.newSince) q = q.gte("first_seen", o.newSince);
  // PostgREST 필터 문법에 쓰이는 문자는 빼고 검색
  const term = (o.q ?? "").replace(/[,()*%\\:."']/g, " ").replace(/\s+/g, " ").trim();
  if (term) q = q.or(`title.ilike.*${term}*,company.ilike.*${term}*`);

  q = q.order("closed_at", { ascending: false, nullsFirst: true }); // 진행 중 먼저, 마감은 끝에
  if (o.sort === "due") {
    q = q.order("due_date", { ascending: true, nullsFirst: false });
  }
  q = q
    .order("first_seen", { ascending: false })
    .order("open_date", { ascending: false, nullsFirst: false })
    .order("key");
  const { data, count, error } = await q.range(o.offset, o.offset + o.limit - 1);
  if (error) throw new Error(`공고를 불러오지 못했습니다: ${error.message}`);
  return { jobs: (data ?? []) as Job[], total: count ?? 0 };
}

/** 웹사이트 목록 필터 → 공통 조회 조건 */
export function getJobs(f: Filters, today: string) {
  return queryJobs({
    q: f.q,
    group: f.group,
    role: f.role,
    company: f.company,
    companyType: f.ctype,
    skills: f.skills,
    emp: f.emp,
    entryOnly: f.level === "entry",
    maxYears: f.level === "le3" ? 3 : f.level === "le5" ? 5 : undefined,
    overseas: f.overseas,
    sort: f.sort,
    closedSince: f.hideClosed || !today ? undefined : daysBefore(today, CLOSED_VISIBLE_DAYS),
    limit: PAGE_SIZE,
    offset: (f.page - 1) * PAGE_SIZE,
  });
}

export type Facets = {
  groups: { group: string; total: number; roles: { role: string; count: number }[] }[];
  companies: { company: string; count: number; company_type: string }[];
  companyTypes: { company_type: string; count: number }[];
  employments: string[];
  skills: { skill: string; count: number }[]; // 진행 중 공고에 나온 횟수 순
  skillsRead: number; // 본문을 읽어 태그를 뽑은 공고 수
};

/** 필터 선택지와 개수. 진행 중 공고 전체를 1,000건씩 나눠 읽는다 (Supabase 한 번 응답 상한) */
export async function getFacets(overseas: boolean): Promise<Facets> {
  "use cache";
  cacheLife("minutes"); // 새 수집 결과가 몇 분 안에 보이게 (데이터는 하루 몇 번만 바뀜)
  cacheTag("jobs");

  const rows: {
    job_group: string;
    job_role: string;
    company: string;
    company_type: string;
    employments: string[];
    skills_all: string[] | null;
    skills: string[] | null;
  }[] = [];
  for (let from = 0; ; from += 1000) {
    let q = supabase
      .from("open_jobs")
      .select("job_group,job_role,company,company_type,employments,skills_all,skills")
      .order("key");
    if (!overseas) q = q.eq("korea", true);
    const { data, error } = await q.range(from, from + 999);
    if (error) throw new Error(`필터 목록을 불러오지 못했습니다: ${error.message}`);
    rows.push(...(data ?? []));
    if (!data || data.length < 1000) break;
  }

  const groups = new Map<string, Map<string, number>>();
  const companies = new Map<string, number>();
  const companyType = new Map<string, string>();
  const types = new Map<string, number>();
  const emps = new Map<string, number>();
  const skills = new Map<string, number>();
  let skillsRead = 0;
  for (const r of rows) {
    if (r.skills !== null) skillsRead++;
    for (const s of r.skills_all ?? []) skills.set(s, (skills.get(s) ?? 0) + 1);
    const g = groups.get(r.job_group) ?? new Map<string, number>();
    g.set(r.job_role, (g.get(r.job_role) ?? 0) + 1);
    groups.set(r.job_group, g);
    companies.set(r.company, (companies.get(r.company) ?? 0) + 1);
    companyType.set(r.company, r.company_type);
    if (r.company_type) types.set(r.company_type, (types.get(r.company_type) ?? 0) + 1);
    for (const e of r.employments ?? []) emps.set(e, (emps.get(e) ?? 0) + 1);
  }
  const last = (g: string) => (g === "기타" || g === "미분류" ? 1 : 0);
  return {
    groups: [...groups.entries()]
      .map(([group, roles]) => ({
        group,
        total: [...roles.values()].reduce((a, b) => a + b, 0),
        roles: [...roles.entries()].map(([role, count]) => ({ role, count })).sort((a, b) => b.count - a.count),
      }))
      .sort((a, b) => last(a.group) - last(b.group) || b.total - a.total),
    companies: [...companies.entries()]
      .map(([company, count]) => ({ company, count, company_type: companyType.get(company) ?? "" }))
      .sort((a, b) => a.company.localeCompare(b.company, "ko")),
    companyTypes: COMPANY_TYPES.filter((t) => types.has(t)).map((t) => ({ company_type: t, count: types.get(t) ?? 0 })),
    employments: [...emps.entries()].filter(([, n]) => n >= 3).sort((a, b) => b[1] - a[1]).map(([e]) => e),
    skills: [...skills.entries()].map(([skill, count]) => ({ skill, count })).sort((a, b) => b.count - a.count),
    skillsRead,
  };
}

export type Run = {
  run_date: string;
  source: string;
  site: string;
  company: string;
  ok: boolean;
  job_count: number;
  korea_count: number;
  error: string;
};

/** 가장 최근 수집 날짜의 사이트별 결과 */
export async function getLatestRuns(): Promise<Run[]> {
  "use cache";
  cacheLife("minutes"); // 새 수집 결과가 몇 분 안에 보이게 (데이터는 하루 몇 번만 바뀜)
  cacheTag("jobs");

  const latest = await supabase.from("collect_runs").select("run_date").order("run_date", { ascending: false }).limit(1);
  if (latest.error) throw new Error(`수집 기록을 불러오지 못했습니다: ${latest.error.message}`);
  const day = latest.data?.[0]?.run_date;
  if (!day) return [];
  const { data, error } = await supabase
    .from("collect_runs")
    .select("run_date,source,site,company,ok,job_count,korea_count,error")
    .eq("run_date", day)
    .order("job_count", { ascending: false });
  if (error) throw new Error(`수집 기록을 불러오지 못했습니다: ${error.message}`);
  return (data ?? []) as Run[];
}

/** 첫 수집일. 이날 모은 공고는 '새 공고'가 아니라 처음 쌓은 목록이다 */
export async function getFirstDay(): Promise<string> {
  "use cache";
  cacheLife("days");
  const { data, error } = await supabase.from("jobs").select("first_seen").order("first_seen").limit(1);
  if (error) throw new Error(`첫 수집일을 불러오지 못했습니다: ${error.message}`);
  return data?.[0]?.first_seen ?? "";
}

/** today(YYYY-MM-DD)에서 n일 전 날짜 */
export function daysBefore(today: string, n: number): string {
  return new Date(Date.parse(today) - n * 86_400_000).toISOString().slice(0, 10);
}

/** 날짜 차이(일). 기준일은 마지막 수집일이라 렌더링이 현재 시각에 의존하지 않는다 */
export function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(to) - Date.parse(from)) / 86_400_000);
}
