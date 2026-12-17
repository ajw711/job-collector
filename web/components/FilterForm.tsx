"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition, type FormEvent } from "react";
import { MAX_SKILLS, type Facets, type Filters } from "@/lib/jobs";

const SKILLS_SHOWN = 24; // 처음에 보이는 기술 수 (많이 나온 순). 나머지는 더 보기로

const LEVELS = [
  ["", "경력 전체"],
  ["entry", "신입 가능"],
  ["le3", "3년 이하"],
  ["le5", "5년 이하"],
] as const;

/** 선택을 바꾸면 바로 URL을 바꿔 다시 조회한다. 빈 값은 URL에서 뺀다. */
export default function FilterForm({ facets, filters }: { facets: Facets; filters: Filters }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [group, setGroup] = useState(filters.group);
  const [ctype, setCtype] = useState(filters.ctype);
  const companies = ctype ? facets.companies.filter((c) => c.company_type === ctype) : facets.companies;
  const roles = facets.groups.find((g) => g.group === group)?.roles ?? [];
  const [moreSkills, setMoreSkills] = useState(false);
  const picked = new Set(filters.skills);
  // 고른 기술은 개수가 적어도 항상 보이게
  const skillList = moreSkills
    ? facets.skills
    : [
        ...facets.skills.filter((s) => picked.has(s.skill)),
        ...facets.skills.filter((s) => !picked.has(s.skill)).slice(0, SKILLS_SHOWN),
      ];

  function go(form: HTMLFormElement) {
    const p = new URLSearchParams();
    for (const [k, v] of new FormData(form)) {
      if (typeof v === "string" && v.trim()) p.append(k, v.trim()); // skill은 여러 개
    }
    const s = p.toString();
    startTransition(() => router.push(s ? `/?${s}` : "/", { scroll: false }));
  }

  const onSubmit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    go(e.currentTarget);
  };

  const select =
    "h-10 min-w-0 rounded-lg border border-zinc-300 bg-white px-3 text-sm text-zinc-900 focus:border-zinc-900 focus:outline-none";

  return (
    <form
      onSubmit={onSubmit}
      onChange={(e) => {
        // 검색어 입력은 '검색' 버튼·Enter로, 나머지(선택·체크)는 바꾸는 즉시 조회
        const t = e.target as unknown as HTMLInputElement;
        if (t.tagName !== "INPUT" || t.type === "checkbox") {
          go(e.currentTarget);
        }
      }}
      className={`flex flex-col gap-3 transition-opacity ${pending ? "opacity-60" : ""}`}
      aria-busy={pending}
    >
      <div className="flex gap-2">
        <input
          name="q"
          defaultValue={filters.q}
          placeholder="제목·회사 검색 (예: 백엔드, 토스)"
          className="h-11 min-w-0 flex-1 rounded-lg border border-zinc-300 bg-white px-4 text-base text-zinc-900 placeholder:text-zinc-400 focus:border-zinc-900 focus:outline-none"
          aria-label="검색어"
        />
        <button type="submit" className="h-11 rounded-lg bg-zinc-900 px-5 text-sm font-medium text-white hover:bg-zinc-700">
          검색
        </button>
      </div>

      <div className="grid grid-cols-2 items-center gap-2 sm:flex sm:flex-wrap">
        <select
          name="ctype"
          value={ctype}
          onChange={(e) => {
            setCtype(e.target.value);
            // 다른 구분의 회사가 골라져 있으면 풀어 준다
            const company = e.currentTarget.form?.elements.namedItem("company") as HTMLSelectElement | null;
            const picked = facets.companies.find((c) => c.company === company?.value);
            if (company && picked && e.target.value && picked.company_type !== e.target.value) company.value = "";
          }}
          className={select}
          aria-label="기업 구분"
        >
          <option value="">기업 구분 전체</option>
          {facets.companyTypes.map((t) => (
            <option key={t.company_type} value={t.company_type}>
              {t.company_type} ({t.count})
            </option>
          ))}
        </select>

        <select
          name="group"
          value={group}
          onChange={(e) => {
            setGroup(e.target.value);
            const role = e.currentTarget.form?.elements.namedItem("role") as HTMLSelectElement | null;
            if (role) role.value = "";
          }}
          className={select}
          aria-label="직군"
        >
          <option value="">직군 전체</option>
          {facets.groups.map((g) => (
            <option key={g.group} value={g.group}>
              {g.group} ({g.total})
            </option>
          ))}
        </select>

        <select name="role" defaultValue={filters.role} className={select} aria-label="직무" disabled={!group}>
          <option value="">직무 전체</option>
          {roles.map((r) => (
            <option key={r.role} value={r.role}>
              {r.role} ({r.count})
            </option>
          ))}
        </select>

        <select name="level" defaultValue={filters.level} className={select} aria-label="경력">
          {LEVELS.map(([v, label]) => (
            <option key={v} value={v}>
              {label}
            </option>
          ))}
        </select>

        <select name="emp" defaultValue={filters.emp} className={select} aria-label="고용형태">
          <option value="">고용형태 전체</option>
          {facets.employments.map((e) => (
            <option key={e} value={e}>
              {e}
            </option>
          ))}
        </select>

        <select name="company" defaultValue={filters.company} className={`${select} sm:max-w-48`} aria-label="회사">
          <option value="">회사 전체</option>
          {companies.map((c) => (
            <option key={c.company} value={c.company}>
              {c.company} ({c.count})
            </option>
          ))}
        </select>

        <select name="sort" defaultValue={filters.sort === "new" ? "" : filters.sort} className={select} aria-label="정렬">
          <option value="">최신순</option>
          <option value="due">마감 임박순</option>
        </select>

        <label className="ml-1 flex items-center gap-2 text-sm text-zinc-700">
          <input type="checkbox" name="overseas" value="1" defaultChecked={filters.overseas} className="size-4 accent-zinc-900" />
          해외 근무 포함
        </label>
        <label className="ml-1 flex items-center gap-2 text-sm text-zinc-700">
          <input type="checkbox" name="closed" value="hide" defaultChecked={filters.hideClosed} className="size-4 accent-zinc-900" />
          마감 공고 숨기기
        </label>

        {pending && <span className="text-sm text-zinc-500">불러오는 중…</span>}
      </div>

      {facets.skills.length > 0 && (
        <fieldset className="flex flex-wrap items-center gap-1.5">
          <legend className="mb-1.5 text-xs text-zinc-500">
            기술 스택 (공고 본문의 자격 요건·우대 사항에 나온 기술 · 여러 개 고르면 모두 나오는 공고만 · 최대 {MAX_SKILLS}개)
          </legend>
          {skillList.map((s) => {
            const on = picked.has(s.skill);
            return (
              <label
                key={s.skill}
                className={`cursor-pointer select-none rounded-full border px-2.5 py-1 text-xs transition has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-zinc-400 ${
                  on ? "border-zinc-900 bg-zinc-900 text-white" : "border-zinc-300 bg-white text-zinc-700 hover:border-zinc-500"
                }`}
              >
                <input
                  type="checkbox"
                  name="skill"
                  value={s.skill}
                  defaultChecked={on}
                  disabled={!on && picked.size >= MAX_SKILLS}
                  className="sr-only"
                />
                {s.skill} <span className={on ? "text-zinc-300" : "text-zinc-400"}>{s.count}</span>
              </label>
            );
          })}
          {facets.skills.length > SKILLS_SHOWN && (
            <button type="button" onClick={() => setMoreSkills((v) => !v)} className="px-2 text-xs text-zinc-500 underline">
              {moreSkills ? "접기" : `더 보기 (${facets.skills.length - SKILLS_SHOWN})`}
            </button>
          )}
        </fieldset>
      )}
    </form>
  );
}
