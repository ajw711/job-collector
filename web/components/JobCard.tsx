import { CLOSED_VISIBLE_DAYS, daysBetween, type Job } from "@/lib/jobs";

const CLOSED_NOTE = `${CLOSED_VISIBLE_DAYS}일 뒤 목록에서 빠짐`;

function Badge({ children, tone = "zinc" }: { children: React.ReactNode; tone?: "zinc" | "blue" | "red" | "green" }) {
  const tones = {
    zinc: "bg-zinc-100 text-zinc-700",
    blue: "bg-blue-50 text-blue-700",
    red: "bg-red-50 text-red-700",
    green: "bg-emerald-50 text-emerald-700",
  };
  return <span className={`rounded-md px-2 py-0.5 text-xs font-medium ${tones[tone]}`}>{children}</span>;
}

/** 공고 한 건. 누르면 원문 채용 페이지로 간다 (본문은 이 사이트에 없다) */
export default function JobCard({ job, today, newSince }: { job: Job; today: string; newSince: string }) {
  const closed = Boolean(job.closed_at);
  const isNew = !closed && newSince !== "" && job.first_seen === newSince;
  const left = !closed && job.due_date ? daysBetween(today, job.due_date) : null;
  const meta = [
    job.careers.filter(Boolean).join(" / "),
    job.employments.join(" / "),
    job.locations.slice(0, 2).join(" / "),
    job.remote ? "재택 가능" : "",
  ].filter(Boolean);

  return (
    <li>
      <a
        href={job.url}
        target="_blank"
        rel="noopener noreferrer"
        className={`block rounded-xl border border-zinc-200 p-4 transition hover:border-zinc-400 hover:shadow-sm ${closed ? "bg-zinc-100 opacity-60" : "bg-white"}`}
      >
        <div className="flex items-center gap-2 text-sm text-zinc-500">
          <span className="font-medium text-zinc-800">{job.company}</span>
          {job.company_type && <span className="text-xs text-zinc-400">{job.company_type}</span>}
          {closed && <Badge>마감됨 {job.closed_at?.slice(5)}</Badge>}
          {isNew && <Badge tone="blue">NEW</Badge>}
          {left !== null && left >= 0 && left <= 7 && <Badge tone="red">{left === 0 ? "오늘 마감" : `D-${left}`}</Badge>}
          {!job.korea && <Badge>해외</Badge>}
        </div>
        <h3 className="mt-1 text-base font-semibold leading-snug text-zinc-900">{job.title}</h3>
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          <Badge>{job.job_role}</Badge>
          {job.entry_ok && <Badge tone="green">신입 가능</Badge>}
          {meta.length > 0 && <span className="text-xs text-zinc-500">{meta.join(" · ")}</span>}
        </div>
        {((job.skills?.length ?? 0) > 0 || (job.skills_pref?.length ?? 0) > 0) && (
          <div className="mt-2 flex flex-wrap items-center gap-1" aria-label="공고 본문에 나온 기술">
            {job.skills?.map((s) => (
              <span key={s} className="rounded border border-zinc-300 px-1.5 py-px text-[11px] text-zinc-700">
                {s}
              </span>
            ))}
            {(job.skills_pref?.length ?? 0) > 0 && <span className="ml-1 text-[11px] text-zinc-400">우대</span>}
            {job.skills_pref?.map((s) => (
              <span key={s} className="rounded border border-dashed border-zinc-300 px-1.5 py-px text-[11px] text-zinc-500">
                {s}
              </span>
            ))}
          </div>
        )}
        <div className="mt-2 text-xs text-zinc-400">
          {closed ? `${job.closed_at}에 채용 페이지에서 내려감 · ${CLOSED_NOTE}` : job.due_date ? `마감 ${job.due_date}` : "상시·채용 시 마감"}
          {job.open_date && ` · 게시 ${job.open_date}`}
        </div>
      </a>
    </li>
  );
}
