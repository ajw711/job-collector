import type { Metadata } from "next";
import { getLatestRuns } from "@/lib/jobs";

export const metadata: Metadata = { title: "수집 현황 · 채용공고 모아보기" };

const SOURCE_LABEL: Record<string, string> = { greeting: "그리팅", greenhouse: "Greenhouse", lever: "Lever", ninehire: "나인하이어", portal: "그룹 채용 포털" };

export default async function StatusPage() {
  const runs = await getLatestRuns();
  const ok = runs.filter((r) => r.ok);
  const total = runs.reduce((a, r) => a + r.job_count, 0);
  const korea = runs.reduce((a, r) => a + r.korea_count, 0);

  return (
    <>
      <h1 className="text-2xl font-bold">수집 현황</h1>
      <p className="mt-1 text-sm text-zinc-600">
        {runs[0]?.run_date ?? "-"} 수집 · 사이트 {ok.length}/{runs.length}곳 정상 · 공고 {total.toLocaleString()}건 (국내{" "}
        {korea.toLocaleString()})
      </p>
      <div className="mt-5 overflow-x-auto rounded-xl border border-zinc-200 bg-white">
        <table className="w-full text-sm">
          <thead className="border-b border-zinc-200 bg-zinc-50 text-left text-zinc-600">
            <tr>
              <th className="px-4 py-2 font-medium">회사</th>
              <th className="px-4 py-2 font-medium">출처</th>
              <th className="px-4 py-2 text-right font-medium">공고</th>
              <th className="px-4 py-2 text-right font-medium">국내</th>
              <th className="px-4 py-2 font-medium">상태</th>
            </tr>
          </thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.site} className="border-b border-zinc-100 last:border-0">
                <td className="px-4 py-2">
                  <a href={r.site} target="_blank" rel="noopener noreferrer" className="hover:underline">
                    {r.company}
                  </a>
                </td>
                <td className="px-4 py-2 text-zinc-600">{SOURCE_LABEL[r.source] ?? r.source}</td>
                <td className="px-4 py-2 text-right tabular-nums">{r.job_count}</td>
                <td className="px-4 py-2 text-right tabular-nums">{r.korea_count}</td>
                <td className="px-4 py-2">
                  {r.ok ? <span className="text-emerald-700">정상</span> : <span className="text-red-700">실패: {r.error}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
