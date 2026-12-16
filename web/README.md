# 채용공고 웹사이트 (web/)

Supabase의 `open_jobs`·`collect_runs`를 읽어 보여 주는 Next.js 앱.

- `/` 공고 목록: 검색, 직군/직무, 경력(신입 가능·3년 이하·5년 이하), 고용형태, 회사, 해외 포함, 정렬.
  필터는 URL에 남아 링크로 공유할 수 있다.
- `/status` 수집 현황: 마지막 수집의 사이트별 결과.
- 공고를 누르면 회사 원문 채용 페이지로 간다. 본문은 이 사이트에 없다.

## MCP 서버 (`/api/mcp`)

Claude 같은 AI 에이전트가 공고를 직접 검색하는 엔드포인트. 읽기 전용, 인증 없음.

- 주소: `https://job-collector-three.vercel.app/api/mcp` (Streamable HTTP)
- 도구
  - `search_jobs`: 검색어, 직군/직무, 회사, 고용형태, 신입만, 최대 요구 연차, 특정 날짜 이후 새 공고, 해외 포함, 마감순, 페이지
  - `list_filters`: 직군·직무·회사·고용형태 이름과 공고 수 (search_jobs에 넘길 정확한 이름)
  - `get_collection_status`: 마지막 수집일, 사이트별 성공/실패

연결 방법
- Claude 웹/데스크톱: 설정 → 커넥터 → 커스텀 커넥터 추가 → 위 주소
- Claude Code: `claude mcp add --transport http job-collector https://job-collector-three.vercel.app/api/mcp`

## 구조

```
lib/supabase.ts         Supabase 클라이언트 (공개 읽기 전용 publishable 키)
lib/jobs.ts             조회 함수. 'use cache' + cacheLife('hours') → 같은 조건은 1시간 동안 DB를 다시 부르지 않음
app/page.tsx            목록. searchParams는 <Suspense> 안에서 읽는다 (Cache Components 규칙)
app/status/page.tsx     수집 현황 (정적 생성, 1시간마다 갱신)
components/FilterForm.tsx  필터 (선택을 바꾸면 바로 URL 변경)
components/JobCard.tsx     공고 카드
app/api/mcp/route.ts    MCP 서버 (mcp-handler, 웹과 같은 조회 함수 사용)
```

NEW 표시는 마지막 수집일에 처음 본 공고에 붙는다. 첫 수집일에는 전부가 처음 본 공고라 붙이지 않는다.
마감 D-day도 현재 시각이 아니라 마지막 수집일 기준이다.

## 로컬 실행

```bash
npm install
npm run dev
```

Supabase 주소·키는 `lib/supabase.ts`에 기본값이 있다. 바꾸려면 환경 변수 `SUPABASE_URL`,
`SUPABASE_PUBLISHABLE_KEY`를 쓴다 (secret 키는 절대 넣지 않는다).

## Vercel 배포

1. [vercel.com/new](https://vercel.com/new)에서 GitHub 저장소 `job-collector`를 Import
2. **Root Directory**를 `web`으로 지정 (Framework: Next.js 자동 인식)
3. 환경 변수는 필요 없음 → Deploy

이후 main에 push하면 자동으로 다시 배포된다.

- 배포 주소: https://job-collector-three.vercel.app
- `vercel.json`의 `regions: ["icn1"]`: 서버 함수를 서울에서 실행한다 (Supabase DB와 사용자 모두 한국).
  기본값(미국 동부)이면 조회마다 태평양을 오간다.
