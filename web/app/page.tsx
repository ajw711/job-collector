import Link from "next/link";
import { Suspense } from "react";
import FilterForm from "@/components/FilterForm";
import JobCard from "@/components/JobCard";
import { getFacets, getFirstDay, getJobs, getLatestRuns, PAGE_SIZE, parseFilters, toQuery } from "@/lib/jobs";

export default function Page({ searchParams }: PageProps<"/">) {
  return (
    <>
      <h1 className="text-2xl font-bold">국내 테크 채용공고</h1>
      <p className="mt-1 text-sm text-zinc-600">
        회사 채용 페이지에서 직접 모은 진행 중 공고. 직무와 경력 조건은 회사마다 다른 표기를 하나의 기준으로 맞췄습니다.
      </p>
      <Suspense fallback={<ResultsSkeleton />}>
        <Results searchParams={searchParams} />
      </Suspense>
    </>
  );
}

async function Results({ searchParams }: { searchParams: PageProps<"/">["searchParams"] }) {
  const filters = parseFilters(await searchParams);
  const [runs, firstDay] = await Promise.all([getLatestRuns(), getFirstDay()]);
  const today = runs[0]?.run_date ?? "";
  const [facets, { jobs, total }] = await Promise.all([getFacets(filters.overseas), getJobs(filters, today)]);
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  // 첫 수집일에는 모든 공고가 '오늘 처음 본' 공고라 NEW 표시를 하지 않는다
  const newSince = today && today !== firstDay ? today : "";

  return (
    <div className="mt-5">
      <FilterForm key={toQuery(filters, { page: 1 })} facets={facets} filters={filters} />

      <div className="mt-5 flex items-baseline justify-between text-sm text-zinc-600">
        <p>
          <strong className="text-zinc-900">{total.toLocaleString()}</strong>건
        </p>
        {today && <p className="text-xs text-zinc-500">기준일 {today}</p>}
      </div>

      {jobs.length === 0 ? (
        <div className="mt-6 rounded-xl border border-dashed border-zinc-300 p-10 text-center text-zinc-500">
          조건에 맞는 공고가 없습니다.{" "}
          <Link href="/" className="underline">
            필터 초기화
          </Link>
        </div>
      ) : (
        <ul className="mt-3 flex flex-col gap-3">
          {jobs.map((job) => (
            <JobCard key={job.key} job={job} today={today} newSince={newSince} />
          ))}
        </ul>
      )}

      {pages > 1 && (
        <nav className="mt-6 flex items-center justify-center gap-3 text-sm" aria-label="페이지">
          {filters.page > 1 ? (
            <Link href={`/${toQuery(filters, { page: filters.page - 1 })}`} className="rounded-lg border border-zinc-300 bg-white px-4 py-2 hover:border-zinc-900">
              이전
            </Link>
          ) : (
            <span className="px-4 py-2 text-zinc-300">이전</span>
          )}
          <span className="text-zinc-600">
            {filters.page} / {pages}
          </span>
          {filters.page < pages ? (
            <Link href={`/${toQuery(filters, { page: filters.page + 1 })}`} className="rounded-lg border border-zinc-300 bg-white px-4 py-2 hover:border-zinc-900">
              다음
            </Link>
          ) : (
            <span className="px-4 py-2 text-zinc-300">다음</span>
          )}
        </nav>
      )}
    </div>
  );
}

function ResultsSkeleton() {
  return (
    <div className="mt-5 animate-pulse" aria-label="불러오는 중">
      <div className="h-11 rounded-lg bg-zinc-200" />
      <div className="mt-3 h-10 w-3/4 rounded-lg bg-zinc-200" />
      <div className="mt-6 flex flex-col gap-3">
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="h-28 rounded-xl bg-zinc-200" />
        ))}
      </div>
    </div>
  );
}
