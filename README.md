# job-collector

웹사이트: **https://job-collector-three.vercel.app** · MCP: `https://job-collector-three.vercel.app/api/mcp`

국내 테크 회사 채용공고를 **기업 원문(채용 시스템)에서 직접** 모으는 프로젝트.

## 수집 (매일 06:17 KST)

- 오늘 리포트 (새 공고·마감 공고): [`data/REPORT.md`](data/REPORT.md)
- 진행 중 공고 표: [`data/jobs.csv`](data/jobs.csv)
- 전체 상태 (처음 본 날, 마감일 포함): `data/jobs.json`

수집 대상은 [`sources.yaml`](sources.yaml)에 있다. 지금은 **그리팅**, **나인하이어**, **Greenhouse**, **Lever**와 **대기업 그룹 채용 포털**(SK·KT·삼성·CJ·네이버·카카오)을 수집한다.

- `korea` 열: 국내 근무 공고면 `True`. 쿠팡·몰로코처럼 해외 법인 공고가 섞인 회사가 있어서
  전부 모으되 근무지로 구분한다. 리포트의 직무별 표는 국내 공고만 센다.

### 그리팅 수집 방식

그리팅 채용 사이트는 페이지 안의 `__NEXT_DATA__` JSON에 그 회사의 진행 중 공고 전체를
직군·직무·경력·고용형태·근무지 같은 **구조화된 값**으로 담아 보낸다. 그래서 회사당 페이지 1번으로
정확하게 모을 수 있다.

- robots.txt를 지킨다. 그리팅은 일반 봇에 `search=yes, ai-train=no`를 허용하므로,
  **검색용 색인(제목·조건·원문 링크)만** 만들고 공고 본문은 복사하지 않는다.
- 그리팅 첫 화면을 닫아 두고 회사 자체 채용 페이지에 공고 목록을 둔 곳(오늘의집)은
  `sources.yaml`에 `list_page`를 적는다. 그 페이지의 그리팅 공고 링크를 모아 공고 상세 페이지를 하나씩 읽는다.
- 마감 처리는 단계적으로 한다.
  1. 사이트를 정상적으로 읽었는데 공고가 안 보이면 '마감 대기'(하루에 한 번만 센다)
  2. **이틀 연속** 안 보이면 마감 (`closed_at`). 그 사이 다시 보이면 대기를 풀고, 마감 뒤 재게시되면 다시 진행 중
  3. 웹사이트·MCP에는 마감 뒤 **7일 동안** '마감됨' 표시로 목록 끝에 남는다
  4. 기록(jobs.json·Supabase)에는 **90일** 남았다가 정리된다
- 접속에 실패한 사이트의 공고는 그대로 둔다.

```
collector/greeting.py    그리팅 페이지 파싱 → 공고 정규화
collector/run.py         수집 실행, 어제 상태와 비교(새 공고/마감), data/ 저장
.github/workflows/collect.yml   매일 실행 → data/ 커밋
```

### 나인하이어 수집 방식

목록 페이지의 `__NEXT_DATA__`에는 첫 페이지(10~25건)만 있고, robots.txt가 `/api/`와 `?page=`를 막는다.
그래서 sitemap.xml에서 진행 중 공고 주소를 전부 얻고, 목록 첫 페이지에 없는 공고만 상세 페이지
(`/job_posting/{id}`)를 1초 간격으로 읽는다. 상세 페이지에도 같은 구조화된 값이 있다.
비활성(`jobPostingIsActive: false`)·`disabled` 공고는 뺀다. 본문은 저장하지 않는다.

### 대기업 그룹 채용 포털 수집 방식

그룹이 직접 운영하는 채용 사이트는 계열사 공고를 한곳에 모은다. 각 사이트가 화면을 그릴 때 부르는
목록 요청을 그대로 1~3번 보내 진행 중 공고 전체를 받는다 (`collector/portals.py`, robots.txt 허용 범위).
공고의 회사 이름은 계열사 이름(SK주식회사(AX), CJ올리브네트웍스, kt ds …)이고, 본문은 읽지 않는다.

| 포털 | 요청 | 비고 |
|---|---|---|
| SK `skcareers.com` | `POST /Recruit/GetRecruitList` | `jobRole=0`이 있어야 함 |
| KT `recruit.kt.com` | `GET /api/recruit?isInProgress=true` | 지원은 recruiter.co.kr로 연결 |
| 삼성 `samsungcareers.com` | `POST /hr/list.data` (HTML 조각) | |
| CJ `recruit.cj.net` | `POST …/searchNewGonggoList.fo` | `zz_close_yn=Y` 제외 |
| 네이버 `recruit.navercorp.com` | `GET /rcrt/loadJobList.do` 10건씩 | 웹툰·클라우드·스노우 포함 |
| 카카오 `careers.kakao.com` | `GET /public/api/job-list?company=ALL` | 그리팅으로 모으는 계열사는 `skip_companies`로 뺌 |
| 한화 `hanwhain.com` | `POST hwadm.hanwhain.com/…/search-rcrt` (JSON) | 신입·경력·인턴 구분은 필터별 조회로 붙임 |
| HD현대 `recruit.hd.com` | `GET /api/v1/jobda/getRecruitNoticeList` | 지난 공고까지 오므로 날짜로 거름 |
| 두산 `career.doosan.com` | `GET /dsp/sa/RecList.jsp` (HTML) | 상세는 폼 전송이라 목록 주소로 연결 |
| 마이다스 `{회사}.recruiter.co.kr` | `POST api-recruiter.recruiter.co.kr/position/v1/jobflex` | `prefix` 헤더로 회사 구분, 접수 중 공고만 |
| 마이다스 구형 `{회사}.recruiter.co.kr/appsite` | `POST /appsite/company/getMainView` | robots.txt가 `/appsite/`만 허용 |

- 마감일이 지난 공고는 포털이 진행 중으로 내려줘도 뺀다.
- 현대오토에버는 그리팅 전용 도메인이라 그리팅 수집기로 모은다.
- **수집하지 않는 곳** (차단·제한을 우회하지 않는다): LG·LG CNS(Cloudflare 봇 확인), 롯데(봇 차단 토큰),
  신세계 그룹 포털(인증 토큰 — 신세계I&C는 recruiter.co.kr로 수집), 포스코·포스코DX(robots.txt 전체 차단),
  현대차그룹 포털(접속 대기열 — 현대오토에버는 그리팅으로 수집).
- IT 계열사 중 채용 사이트를 모르는 곳은 `companies.yaml`에 넣어 ATS 판별(`ats-survey`)로 찾는다.

### Greenhouse·Lever 수집 방식

두 곳 모두 공개 API가 회사의 진행 중 공고 전체를 한 번에 준다 (robots.txt 허용 범위).

- Greenhouse: `boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`
- Lever: `api.lever.co/v0/postings/{slug}?mode=json`

경력 조건이 구조화돼 있지 않아서 `collector/experience.py`가 본문에서 연차를 추정한다.

- **'자격 요건' 구역만** 본다 ('우대 사항'의 연차는 무시). 그런 구역이 없으면 추정하지 않는다.
- 한국어("경력 3년 이상"), 영어("5+ years"), 일본어("3年以上")와 제목의 "(5년 이상)"을 읽는다.
- 결과는 `경력 3년+ (본문)`, `신입 가능 (본문)`처럼 표시해 그리팅의 구조화된 값과 구분한다.
- 본문은 연차만 뽑고 버린다. 저장하지 않는다.

```
collector/greenhouse.py  Greenhouse API → 공고 정규화
collector/lever.py       Lever API → 공고 정규화
collector/experience.py  본문 '자격 요건'에서 요구 연차 추정
collector/models.py      공통 Job 모델, 국내 근무 판정
```

로컬 실행: `python -m collector.run --only 컬리 --out /tmp/data`

### 직무 분류 (`collector/classify.py`)

회사마다 직군·직무 이름이 제각각이라("Engineering", "Tech", 팀 이름 …) 공통 분류로 맞춘다.

- 근거 순서: 공고 제목 → 제목의 [꼬리표] → 회사가 붙인 직무 → 직군. 어떤 근거로 정했는지 `classified_by`에 남는다.
- 직군/직무: 개발(백엔드, 프론트엔드, 모바일, 풀스택, DevOps·인프라, 보안, QA, 반도체·하드웨어, 임베디드·시스템SW …),
  데이터·AI, 디자인, 기획·PM, 마케팅, 영업·사업, MD·커머스, 경영지원, 운영·CS, 콘텐츠, 생산·현장, 기타(인재풀·커피챗 등 비공고)
- 경력: `entry_ok`(신입·인턴·경력무관·N년 이하 지원 가능), `min_years`(요구 최소 연차).
  "주니어"는 신입으로 보지 않는다 (실제로 경력 3~4년 이상을 요구한 공고가 있었다).
- 규칙은 매 실행마다 전체 공고에 다시 적용되므로, 규칙을 고치면 과거 공고도 바로 바뀐다.
  틀린 분류를 발견하면 규칙을 고치고 `tests/test_classify.py`에 그 제목을 예시로 추가한다.

### 기술 태그 (`collector/skills.py`)

공고 본문에서 **정해 둔 기술 이름만** 뽑아 `skills`(주요 업무·자격 요건)와 `skills_pref`(우대 사항에만 나온 것)에 넣는다.
본문 자체는 저장하지도, 사이트에 보여 주지도 않는다.

- Greenhouse·Lever: 목록 API에 본문이 같이 와서 바로 뽑는다.
- 그리팅·나인하이어: 목록에 본문이 없어 **처음 보는 공고만** 상세 페이지를 읽는다. 모든 사이트 목록을 다 모은 뒤 한 줄로 1.5초 간격, 하루 300건까지 읽고, 연달아 3번 막히면 그날은 멈춘다 (동시에 읽었더니 그리팅이 403으로 막았음).
  한 번 뽑은 태그는 다음 날부터 지난 기록을 그대로 쓴다. 상세 페이지를 못 읽어도 사이트를 실패로 보지 않고 다음 날 다시 시도한다.
- 대기업 포털: 본문이 이미지인 곳이 많아 아직 뽑지 않는다 (`null` = 읽지 않음, `[]` = 읽었지만 해당 기술 없음).
- 새 기술을 넣으려면 `SKILLS` 목록에 (이름, 정규식)을 더한다. 일반 영어 단어와 겹치는 이름은 `CASE_SENSITIVE`에 넣는다.

## Supabase 저장소

매 수집 후 `data/jobs.json`을 Supabase(Postgres)에 그대로 옮긴다 (`collector/supabase_sync.py`).
웹사이트와 MCP는 여기서 읽는다. git의 `data/`는 그대로 남아 백업·변경 이력 역할을 한다.

| 테이블·뷰 | 내용 |
|---|---|
| `jobs` | 공고 전체 (마감 90일 이내 포함). jobs.json의 거울: 추가·갱신·삭제를 그대로 반영 |
| `open_jobs` | 진행 중 공고만 (`closed_at is null`) |
| `collect_runs` | 실행일·사이트별 성공/실패, 공고 수 |

- 읽기: 누구나 (anon/publishable 키). 공고 제목·조건·링크만 있는 공개 정보다.
- 쓰기: secret 키(GitHub Actions)만. 공개 키로는 쓰기 권한 자체가 없다.
- 스키마: [`supabase/migrations/0001_init.sql`](supabase/migrations/0001_init.sql)

### 처음 설정 (1회)

1. [supabase.com](https://supabase.com)에서 무료 프로젝트 생성 (지역: Northeast Asia (Seoul))
2. 대시보드 → **SQL Editor** → `supabase/migrations/0001_init.sql` 내용을 붙여 넣고 Run
3. 대시보드 → **Project Settings → API Keys**에서 secret 키(`sb_secret_…`) 복사,
   **Data API**(또는 Project Settings)에서 Project URL(`https://<id>.supabase.co`) 복사
4. GitHub 저장소 → **Settings → Secrets and variables → Actions → New repository secret**
   - `SUPABASE_URL` = Project URL
   - `SUPABASE_SECRET_KEY` = secret 키
5. Actions → **Collect jobs** → Run workflow. 로그의 `Sync to Supabase` 단계에
   `supabase: {'upserted': …}`가 보이면 끝

시크릿이 없으면 동기화 단계는 건너뛰고, 실패해도 수집·커밋은 계속된다
(다음 실행 때 전체를 다시 맞추므로 저절로 복구된다).

## 채용 시스템 분포 조사

수집기를 만들기 전에, 회사들이 어떤 채용 시스템(그리팅, Greenhouse, Lever, 자체 사이트 …)을
쓰는지 먼저 판별한다. 이 분포를 보고 어떤 수집기부터 만들지 정한다.

- 결과 요약: [`results/SUMMARY.md`](results/SUMMARY.md)
- 회사별 결과: [`results/ats_survey.csv`](results/ats_survey.csv)

### 구조

```
companies.yaml                 조사 대상 회사 후보 (이름, 분야, 도메인, 채용 페이지)
survey/detect_ats.py           판별기
tests/                         네트워크 없이 돌아가는 판별 로직 테스트
.github/workflows/ats-survey.yml   GitHub Actions에서 판별 실행 → results/ 커밋
```

### 판별 방법

1. `careers` 주소가 있으면 그 페이지를 열어 채용 시스템 흔적(호스트)을 찾는다.
2. 없으면 홈페이지에서 '채용·careers' 링크를 찾아 따라간다.
3. 그래도 모르면 Greenhouse·Lever 공개 API와 그리팅 서브도메인을 영문 ID로 찔러 본다.

모든 요청 전에 robots.txt를 확인하고, 회사당 요청은 몇 번으로 제한한다.

### 실행

GitHub Actions: `companies.yaml`이나 `survey/`가 바뀌면 자동 실행되고, Actions 탭에서 수동 실행도 된다.

로컬:

```bash
pip install -r requirements.txt
python -m pytest -q
python -m survey.detect_ats --only 토스   # 한 회사만 확인
python -m survey.detect_ats               # 전체
```

### 회사 추가·수정

`companies.yaml`에 한 줄 추가하면 다음 실행 때 판별된다.
결과에서 `unreachable`(접속 실패), `unknown`(채용 페이지 못 찾음)으로 나온 곳은 도메인이나 `careers` 주소를 고치면 된다.

## 다음 단계

1. ~~그리팅 수집기~~, ~~Greenhouse·Lever~~ (완료) → Ashby·Workable, 주요 대기업 자체 사이트 순으로 추가
2. ~~Supabase(Postgres) 저장소~~ (코드 완료, 프로젝트 생성·시크릿 등록 필요)
3. ~~Vercel 웹사이트~~ (완료: https://job-collector-three.vercel.app)
4. ~~Claude용 MCP 엔드포인트~~ (완료: `https://job-collector-three.vercel.app/api/mcp`, 사용법은 web/README.md)

## 기업 구분

공고마다 `company_type`을 붙인다 (`collector/company_type.py`). 사이트·MCP의 '기업 구분' 필터에 쓴다.

| 구분 | 정하는 방법 |
|---|---|
| IT서비스(SI) | 회사 이름이 그룹 IT 계열사 (SK AX, CJ올리브네트웍스, 현대오토에버, 신한DS 등) |
| 금융 | 그룹·기업 채용 포털에서 온 은행·보험·증권 등 |
| 대기업·중견 | 그 밖의 그룹·기업 채용 포털 공고 |
| 테크·플랫폼 | 그리팅·나인하이어·Greenhouse·Lever, 네이버·카카오 |
| 외국계 | `sources.yaml`에 `type: 외국계`로 적은 곳 |

`sources.yaml`에서 사이트별로 `type:`을 적으면 그 값이 우선이다 (단, SI 계열사 이름 규칙이 가장 먼저).
Supabase에는 `supabase/migrations/0002_company_type.sql`로 열을 추가한다.
