import { createMcpHandler } from "mcp-handler";
import { z } from "zod";
import { cleanSkills, CLOSED_VISIBLE_DAYS, COMPANY_TYPES, daysBefore, MAX_SKILLS, getFacets, getFirstDay, getLatestRuns, queryJobs, type Job } from "@/lib/jobs";

/**
 * 채용공고 MCP 서버 (읽기 전용, 인증 없음).
 * 주소: https://job-collector-three.vercel.app/api/mcp  (Streamable HTTP, stateless)
 * 웹사이트와 같은 Supabase 데이터·같은 조회 코드를 쓴다.
 */

const SITE = "https://job-collector-three.vercel.app";

const INSTRUCTIONS = `국내 테크 회사·대기업(SK·KT·삼성·CJ·네이버·카카오 등) 채용공고 검색 서버. 매일 아침(KST 06:17) 회사 채용 페이지(그리팅·나인하이어·Greenhouse·Lever·대기업 그룹 채용 포털)에서 직접 모은 진행 중 공고를 조회한다.
- 직무는 회사마다 다른 표기를 공통 분류(job_group / job_role)로 맞췄다. 정확한 이름은 list_filters로 확인한 뒤 search_jobs에 넘긴다.
- 경력: entry_ok=true면 신입·인턴·경력무관 지원 가능, min_years는 요구 최소 연차(0=신입 가능, null=정보 없음).
  careers에 '(본문)'이 붙은 값은 공고 본문의 자격 요건에서 추정한 값이라 원문 확인이 필요하다.
- 기업 구분(company_type): 대기업·중견 / IT서비스(SI, 그룹 IT 계열사) / 금융 / 테크·플랫폼(네이버·카카오·스타트업) / 외국계.
- 기본은 국내 근무 공고만. 해외 법인 공고까지 보려면 include_overseas=true.
- 기본은 진행 중 공고만. 채용 페이지에서 이틀 연속 안 보이면 마감으로 본다. 최근 마감까지 보려면 include_recently_closed=true.
- 기술 태그: skills는 공고 본문의 주요 업무·자격 요건에 나온 기술, skills_pref는 우대 사항에만 나온 기술이다 (정해 둔 기술 이름만 뽑은 것).
  null이면 아직 본문을 읽지 않은 공고(대기업 포털 등)라 기술 조건으로 걸러지지 않는다. 빈 목록이면 읽었지만 해당 기술이 없다.
  search_jobs의 skills로 거르면 필수·우대 어느 쪽에든 모두 나오는 공고만 남는다. 이름은 list_filters의 skills에서 확인한다.
  지원자와 맞춰 볼 때는 skills(필수)를 먼저 보고, skills_pref는 가산점으로 본다.
- 공고 본문은 없다. 자세한 내용과 지원은 url(원문)에서.`;

const LIMIT_MAX = 50;

function compact(j: Job) {
  return {
    company: j.company,
    company_type: j.company_type,
    title: j.title,
    skills: j.skills, // null = 본문을 아직 못 읽음
    skills_pref: j.skills_pref,
    url: j.url,
    job_group: j.job_group,
    job_role: j.job_role,
    careers: j.careers,
    entry_ok: j.entry_ok,
    min_years: j.min_years,
    employments: j.employments,
    locations: j.locations,
    remote: j.remote,
    korea: j.korea,
    open_date: j.open_date,
    due_date: j.due_date, // null = 상시채용·채용 시 마감
    first_seen: j.first_seen,
    closed_at: j.closed_at, // null = 진행 중. 값이 있으면 그날 채용 페이지에서 내려감
  };
}

const json = (value: unknown) => ({ content: [{ type: "text" as const, text: JSON.stringify(value) }] });

const failure = (e: unknown) => ({
  isError: true,
  content: [{ type: "text" as const, text: `조회 실패: ${e instanceof Error ? e.message : String(e)}` }],
});

const READ_ONLY = { readOnlyHint: true, destructiveHint: false, idempotentHint: true, openWorldHint: false };

const handler = createMcpHandler(
  (server) => {
    server.registerTool(
      "search_jobs",
      {
        title: "채용공고 검색",
        description:
          "진행 중인 국내 테크 채용공고를 조건으로 검색한다. 결과는 최신순(처음 수집된 날 기준). " +
          "job_group·job_role·company·employment는 list_filters가 돌려주는 이름을 그대로 써야 한다.",
        inputSchema: z.object({
          query: z.string().max(50).optional().describe("제목·회사 이름에 들어간 단어 (예: 백엔드, Kotlin, 토스)"),
          job_group: z.string().optional().describe("공통 직군 (예: 개발, 데이터·AI, 디자인, 기획·PM)"),
          job_role: z.string().optional().describe("공통 직무 (예: 백엔드, 프론트엔드, ML·AI 엔지니어)"),
          company: z.string().optional().describe("회사 이름 (정확히 일치)"),
          company_type: z.enum(COMPANY_TYPES).optional().describe("기업 구분 (예: IT서비스(SI)는 그룹 IT 계열사만)"),
          skills: z
            .array(z.string().max(30))
            .max(MAX_SKILLS)
            .optional()
            .describe("이 기술이 모두 본문(필수 또는 우대)에 나오는 공고만 (예: [\"Java\", \"Kubernetes\"]). 이름은 list_filters의 skills"),
          employment: z.string().optional().describe("고용형태 (예: 정규직, 계약직, 인턴)"),
          entry_only: z.boolean().optional().describe("true면 신입·인턴·경력무관 지원 가능 공고만"),
          max_years: z.number().int().min(0).max(20).optional().describe("요구 최소 연차가 이 값 이하인 공고만 (연차 정보 없는 공고는 빠짐)"),
          new_since: z
            .string()
            .regex(/^\d{4}-\d{2}-\d{2}$/)
            .optional()
            .describe("이 날짜(YYYY-MM-DD, KST) 이후 처음 수집된 공고만. 새 공고 확인용"),
          include_overseas: z.boolean().optional().describe("해외 근무 공고도 포함 (기본 false)"),
          include_recently_closed: z
            .boolean()
            .optional()
            .describe(`최근 ${CLOSED_VISIBLE_DAYS}일 안에 마감된 공고도 포함 (기본 false). 마감 공고는 결과 끝에, closed_at에 날짜`),
          sort: z.enum(["newest", "deadline"]).optional().describe("newest(기본) 또는 deadline(마감 임박순, 상시채용은 뒤로)"),
          limit: z.number().int().min(1).max(LIMIT_MAX).optional().describe(`가져올 개수 (기본 20, 최대 ${LIMIT_MAX})`),
          offset: z.number().int().min(0).max(5000).optional().describe("건너뛸 개수 (다음 페이지용)"),
        }),
        annotations: READ_ONLY,
      },
      async (a) => {
        try {
          const limit = a.limit ?? 20;
          const today = a.include_recently_closed ? (await getLatestRuns())[0]?.run_date : undefined;
          const offset = a.offset ?? 0;
          const { jobs, total } = await queryJobs({
            q: a.query,
            group: a.job_group,
            role: a.job_role,
            company: a.company,
            companyType: a.company_type,
            skills: a.skills ? cleanSkills(a.skills) : undefined,
            emp: a.employment,
            entryOnly: a.entry_only,
            maxYears: a.max_years,
            newSince: a.new_since,
            overseas: a.include_overseas,
            sort: a.sort === "deadline" ? "due" : "new",
            closedSince: today ? daysBefore(today, CLOSED_VISIBLE_DAYS) : undefined,
            limit,
            offset,
          });
          return json({
            total,
            returned: jobs.length,
            next_offset: offset + jobs.length < total ? offset + jobs.length : null,
            jobs: jobs.map(compact),
          });
        } catch (e) {
          return failure(e);
        }
      },
    );

    server.registerTool(
      "list_filters",
      {
        title: "직무·회사 목록",
        description:
          "search_jobs에 쓸 수 있는 공통 직군·직무, 기업 구분, 회사, 고용형태, 기술 이름과 각각의 진행 중 공고 수를 돌려준다.",
        inputSchema: z.object({
          include_overseas: z.boolean().optional().describe("해외 근무 공고도 세기 (기본 false)"),
        }),
        annotations: READ_ONLY,
      },
      async (a) => {
        try {
          const f = await getFacets(a.include_overseas ?? false);
          return json({
            job_groups: f.groups.map((g) => ({ job_group: g.group, count: g.total, job_roles: g.roles.map((r) => ({ job_role: r.role, count: r.count })) })),
            company_types: f.companyTypes,
            companies: f.companies,
            employments: f.employments,
            skills: f.skills,
            skills_read: f.skillsRead, // 본문을 읽어 기술 태그를 뽑은 공고 수 (나머지는 기술 조건으로 걸러지지 않음)
          });
        } catch (e) {
          return failure(e);
        }
      },
    );

    server.registerTool(
      "get_collection_status",
      {
        title: "수집 현황",
        description: "마지막 수집 날짜, 사이트별 성공/실패와 공고 수. 데이터가 언제 기준인지 확인할 때 쓴다.",
        inputSchema: z.object({}),
        annotations: READ_ONLY,
      },
      async () => {
        try {
          const [runs, firstDay] = await Promise.all([getLatestRuns(), getFirstDay()]);
          return json({
            last_collected: runs[0]?.run_date ?? null,
            first_collected: firstDay || null,
            sites_ok: runs.filter((r) => r.ok).length,
            sites_total: runs.length,
            jobs_total: runs.reduce((n, r) => n + r.job_count, 0),
            jobs_korea: runs.reduce((n, r) => n + r.korea_count, 0),
            failed: runs.filter((r) => !r.ok).map((r) => ({ company: r.company, site: r.site, error: r.error })),
            sites: runs.map((r) => ({ company: r.company, source: r.source, jobs: r.job_count, korea: r.korea_count, ok: r.ok })),
            website: SITE,
          });
        } catch (e) {
          return failure(e);
        }
      },
    );
  },
  {
    serverInfo: { name: "job-collector", version: "1.0.0" },
    instructions: INSTRUCTIONS,
  },
);

export { handler as GET, handler as POST };
