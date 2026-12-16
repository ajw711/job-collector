# job-collector

국내 테크 회사 채용공고를 **기업 원문(채용 시스템)에서 직접** 모으는 프로젝트.

## 지금 단계: 채용 시스템 분포 조사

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

1. 분포를 보고 많이 쓰이는 채용 시스템 순서로 수집기 작성
2. Supabase(Postgres)에 저장 + 매일 자동 수집
3. Vercel 웹사이트 (검색·필터)
4. Claude용 MCP 엔드포인트
