import type { Metadata } from "next";
import Link from "next/link";
import "./globals.css";

export const metadata: Metadata = {
  title: "테크 채용공고 모아보기",
  description: "국내 테크 회사 채용공고를 회사 채용 페이지에서 직접 모아 매일 업데이트합니다.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="ko" className="h-full antialiased">
      <body className="flex min-h-full flex-col bg-zinc-50 text-zinc-900">
        <header className="border-b border-zinc-200 bg-white">
          <nav className="mx-auto flex h-14 max-w-4xl items-center gap-6 px-4">
            <Link href="/" className="font-bold">
              채용공고 모아보기
            </Link>
            <Link href="/" className="text-sm text-zinc-600 hover:text-zinc-900">
              공고
            </Link>
            <Link href="/status" className="text-sm text-zinc-600 hover:text-zinc-900">
              수집 현황
            </Link>
          </nav>
        </header>
        <main className="mx-auto w-full max-w-4xl flex-1 px-4 py-6">{children}</main>
        <footer className="border-t border-zinc-200 py-6 text-center text-xs leading-relaxed text-zinc-500">
          매일 아침 각 회사 채용 페이지(그리팅·나인하이어·Greenhouse·Lever·대기업 그룹 채용 포털)에서 공고를 모읍니다. 공고 내용과 지원은 원문 페이지에서
          확인하세요.
          <br />
          <a href="https://github.com/ajw711/job-collector" className="underline hover:text-zinc-800">
            github.com/ajw711/job-collector
          </a>
        </footer>
      </body>
    </html>
  );
}
