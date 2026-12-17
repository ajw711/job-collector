"""직무 분류 통일.

회사마다 직군·직무 이름이 제각각이라("Engineering", "Tech", "R&D", 팀 이름 …)
공고 제목을 1순위로, 회사가 붙인 직무 → 직군을 2·3순위로 보고 공통 분류에 맞춘다.

- 규칙은 위에서부터 먼저 맞는 것이 이긴다. 그래서 구체적인 규칙을 위에 둔다.
  예: '보안 엔지니어'는 개발 일반보다 '보안'이 먼저, 'QA 엔지니어'는 'QA'가 먼저.
- 결과에는 어떤 근거(title / occupation / field)로 분류했는지 남겨 검증할 수 있게 한다.
- 새 패턴이 보이면 RULES에 한 줄 추가하고 tests/test_classify.py에 예시를 넣는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

# (직군, 직무, 정규식). 대소문자 무시.
RULES: list[tuple[str, str, str]] = [
    # ── 실제 공고가 아닌 것
    ("기타", "인재풀·비공고", r"talent\s*pool|인재\s*(풀|pool|등록|DB)|상시\s*지원서|coffee\s*chat|커피\s*챗|티타임|(employee|external)\s*referral|talent\s*network|referral\s*program|사내\s*추천"),
    # ── 개발 중 다른 분야와 헷갈리기 쉬운 것부터 (보안 연구원 ≠ AI 연구, NPU 컴파일러 ≠ 하드웨어)
    ("개발", "보안", r"보안|security|pentest|모의\s*해킹|침해|\bCERT\b|red\s*(team|ops)|취약점|정보\s*보호|exploit|리버싱|역공학|멀웨어|malware|위협\s*분석|threat|\bCTI\b|data\s*protection|개인\s*정보"),
    ("개발", "ERP·SI", r"\bSAP\b|\bERP\b|\bMES\b|\bSI\s*(사업|프로젝트|개발)|\bITO\b"),
    ("개발", "임베디드·시스템SW", r"임베디드|embedded|firmware|펌웨어|compiler|컴파일러|kernel|커널|driver\s*(개발|engineer)|드라이버\s*개발|runtime|런타임|system\s*software|시스템\s*소프트웨어|\bSDK\b|\bBSP\b|\bFW\b"),
    # ── 데이터·AI
    ("데이터·AI", "데이터 엔지니어", r"data\s*engineer|data\s*pipeline|데이터\s*엔지니어|데이터\s*플랫폼|data\s*platform|\bDBA\b|database\s*engineer|DB\s*엔지니어"),
    ("데이터·AI", "데이터 분석·사이언스", r"data\s*analysis\s*(director|lead|manager|,)|data\s*(analyst|scien|analytics|&\s*analytics)|applied\s*scien|데이터\s*(분석|사이언)|\bBI\b|analytics\s*engineer"),
    ("데이터·AI", "AI 리서치", r"research\s*scientist|ai\s*research|ai\s*연구|딥러닝\s*연구|리서처|researcher"),
    ("데이터·AI", "ML·AI 엔지니어", r"machine\s*learning|\bML\b|mlops|머신\s*러닝|딥\s*러닝|\bAI\s*(엔지니어|engineer|개발)|\bLLM\b|inference|추론|경량화|model\s*optim|quantization|vision\s*ai|컴퓨터\s*비전|computer\s*vision|perception|자연어|\bNLP\b|\bDNN\b|인공\s*지능"),
    # ── 반도체·하드웨어 (Physical Design - Backend, NoC Design 같은 칩 설계 용어를 웹·디자인보다 먼저)
    ("개발", "반도체·하드웨어", r"\bH/?W\b|\bRTL\b|\bFPGA\b|\bSoC\b|\bASIC\b|\bNPU\b|\bNoC\b|\bPCIe\b|\bDDR\b|\bSI/PI\b|반도체|하드웨어|hardware|회로|\bDV\b|design\s*(verification|validation)|physical\s*design|ip\s*design|subsystem|\bPCB\b|\bFAE\b|field\s*application|silicon|칩\s*설계|\bPHY\b|yield|foundry|파운드리|\brack\b|thermal|mechanical\s*engineer|power\s*engineer|기구\s*설계"),
    # ── 개발: 구체적인 것부터
    ("개발", "QA·테스트", r"\bQA\b|\bSQA\b|\bSDET\b|test\s*engineer|테스트\s*엔지니어|품질\s*보증|quality\s*engineer|software\s*quality"),
    ("개발", "모바일", r"\biOS\b|android|안드로이드|모바일\s*(앱|개발|엔지니어)|mobile\s*(engineer|developer)|flutter|react\s*native"),
    ("개발", "프론트엔드", r"front[\s-]*end|프론트\s*엔드|프론트엔드|웹\s*프론트|web\s*front|웹\s*퍼블리|퍼블리셔"),
    ("개발", "백엔드", r"back[\s-]*end|백\s*엔드|서버\s*(개발|엔지니어|프로그래머)|server\s*(engineer|developer)|API\s*개발"),
    ("개발", "풀스택", r"full[\s-]*stack|풀\s*스택|product\s*engineer|프로덕트\s*엔지니어"),
    ("개발", "DevOps·인프라", r"devops|데브옵스|\bSRE\b|site\s*reliability|인프라(?!\s*(금융|투자|사업|자산))|infra(?!structure\s*(finance|invest))|cloud\s*(engineer|platform)|클라우드\s*엔지니어|네트워크\s*엔지니어|network\s*engineer|시스템\s*엔지니어|코어망|GPUaaS\s*기술|클라우드\s*(SA|아키텍트)|cloud\s*architect|kubernetes|platform\s*engineer|플랫폼\s*엔지니어|technical\s*architect|\bTA\b"),
    ("개발", "게임 클라이언트", r"\bunity\b|unreal|언리얼|유니티|클라이언트\s*(개발|프로그래머|엔지니어)|client\s*(developer|engineer|programmer)|게임\s*프로그래머"),
    # ── 기획 (레벨 디자인은 디자인보다 먼저)
    ("기획·PM", "서비스·게임 기획", r"게임\s*기획|레벨\s*디자|(system|level|combat|game)\s*designer|game\s*director|게임\s*디렉터"),
    # ── 디자인
    ("디자인", "프로덕트 디자인", r"product\s*design|프로덕트\s*디자|UI\s*/?\s*UX|\bUX\b|\bUI\b\s*디자|서비스\s*디자|웹\s*디자|앱\s*디자"),
    ("디자인", "그래픽·브랜드·영상", r"graphic|그래픽|브랜드\s*디자|motion|모션|영상|video|애니메이|animat|\bVFX\b|\bCG\b|일러스트|원화|\b[23]D\b|아트|\bart\b|디자이너|designer|디자인|design(?!\s*(engineer|verification|validation))"),
    # ── 기획·PM
    ("기획·PM", "PM·PO", r"product\s*(manager|owner)|프로덕트\s*(매니저|오너)|\bP[MO]\b|\bTPM\b|project\s*manager|program\s*manager|(product|program|project)\s*management|product\s*lead|프로젝트\s*매니저|제품\s*기획|product\s*development"),
    ("기획·PM", "서비스·게임 기획", r"서비스\s*기획|IT\s*기획|기획자|기획\s*담당|product\s*planner|planner|콘텐츠\s*기획|시스템\s*기획"),
    # ── 비즈니스 (팀 이름 'Growth실'에 끌려가지 않게 영업·사업을 마케팅보다 먼저)
    ("영업·사업", "영업·세일즈", r"sales|세일즈|영업|account\s*(manager|executive|management)|\bAE\b|key\s*account|고객\s*성공|customer\s*success|solutions?\s*architect|솔루션즈?\s*아키텍트|consultant|컨설턴트|기술\s*영업|수익화|monetiz|판매\s*(계약직|직)|직영점|지사\s*관리|brand\s*solutions"),
    ("영업·사업", "사업개발·전략", r"business\s*development|\bBD\b|사업\s*개발|신사업|사업\s*기획|사업\s*전략|전략\s*기획|경영\s*기획|제휴|corporate\s*development|business\s*analyst|strategy|strategic|파트너십|partnership|\bCoS\b|chief\s*of\s*staff|deployment\s*strategist|entrepreneur\s*in\s*residence|\bEIR\b|비즈니스\s*(기획|분석)|(점포|부동산|지점|매장|입지)\s*개발|출점|process\s*innovation|\bPI\b|\bESG\b"),
    ("마케팅", "마케팅", r"마케터|마케팅|marketing|marketer|그로스|growth|\bCRM\b|브랜드\s*매니저|brand\s*manager|퍼포먼스|\bPR\b|public\s*relations|brand\s*management|홍보|커뮤니케이션|커뮤니티|community"),
    ("MD·커머스", "MD·커머스", r"\bA?MD\b|머천다이|상품\s*기획|바이어|buyer|카테고리\s*매니저|category\s*manager|소싱|sourcing|commerce\s*lead|커머스\s*리드"),
    ("경영지원", "재무·회계·법무", r"재무|회계|예산|특허|지식\s*재산|financ|accounting|FP&A|세무|\bIR\b|투자|investment|venture|법무|legal|compliance|컴플라이언스|\bAML\b|감사|audit|리스크|risk|변호사|counsel|수수료|지출|공시|후선|신탁|법규|public\s*policy|통신\s*비밀"),
    ("경영지원", "인사·총무", r"\bHR\b|인사|채용\s*(담당|스크리닝)|노무|employee\s*relation|\bER\b|executive\s*assist|리크루터|recruit|talent\s*acq|people|피플|총무|\bGA\b|admin|경영\s*지원|비서|assistant(?!\s*manager)|(업무|사무)\s*(보조|지원)|대체\s*업무|헤드헌|compensation|payroll|급여|\bHRM\b|\bHRD\b|기업\s*문화"),
    ("운영·CS", "운영·CS", r"\bCX\b|\bCS\b|고객\s*(지원|상담|경험|이슈)|customer\s*service|supply\s*(chain|planning)|\bSCM\b|지점\s*관리|branch\s*manage|상담|운영|operation|로컬라이|localiz|배차|모니터링|어드민|번역|통역|translat|라벨링|labell?ing|data\s*collection|텔러|teller|카탈로그|catalog|in-?stock|pricing|\bops\b"),
    ("콘텐츠", "콘텐츠·에디터", r"콘텐츠|컨텐츠|contents?|에디터|editor|작가|writer|크리에이터|creator|\bPD\b|웹툰|스토리"),
    # ── 소프트웨어가 아닌 연구개발·엔지니어링 (대기업 공고의 '연구개발', '엔지니어'가 SW 개발로 가지 않게)
    ("엔지니어링·R&D(비SW)", "건설·설비·장비", r"건축|토목|조경|설계\s*직무|construction|HVAC|공조|계장|전기\s*(설계|엔지니어)|electrical|플랜트\s*설계|기계\s*설계|장비\s*개발|기술\s*감독|제품\s*인증|인증\s*취득"),
    ("생산·현장", "생산·품질·안전", r"생산|제조|manufactur|품질\s*관리|quality|\bEHS\b|안전|safety|보건|물류|logistics|센터|약사|driver|드라이버|현장|시공|인테리어|설계\s*관리|\bPCM\b|설비|구매|purchas|procurement|조달|\bFC\b|풀필먼트|fulfil|운전원|검수|운송|배관|플랜트|plant|기술직|오퍼레이터|operator|유지\s*보수|maint|검사원|비파괴|공정\s*관리|후공정|기간제|기술\s*서비스|기술\s*계약직|중장비|정비|훈련생|\bFSR\b|\bF/T\b|test\s*기술|보세사|보세\s*(구역|창고|운송)|\bSHE\b|환경\s*관리|외주\s*관리"),
    # 생산직(베이커리 생산 등)은 위 생산 규칙이 먼저 가져간다
    ("엔지니어링·R&D(비SW)", "연구개발(식품·화학·바이오 등)", r"식품|발효|제빵|베이커리|메뉴\s*개발|프리믹스|빙과|소재\s*(개발|연구)|화학|화장품|제약|신약|바이오|배양|합성|제형|임상|배터리|이차\s*전지|양극|음극|전해질|\bfood\b|연구직|연구\s*보조"),
    ("경영지원", "연구기획·과제관리", r"연구\s*기획|과제|국책|R&D\s*project|정산"),
    ("교육", "강사·코칭", r"강사|선생님|코칭|tutor|교사|튜터|교육\s*(매니저|담당)|교육생"),
    ("영업·사업", "사업개발·전략", r"\bbusiness\b|\bbiz\b|사업|\bplanning\b"),
    # ── AI 관련 말이 있지만 위의 PM·백엔드 등에 안 걸린 것 (AI Agent Engineer, Research Engineer 등)
    ("데이터·AI", "ML·AI 엔지니어", r"AI\s*agent|gen\s*AI|LLMOps|AI\s*모델|foundation\s*model|research\s*engineer|AI\s*transformation"),
    ("기타", "기타 직무", r"조종사|pilot|승무원|스포츠직|스타일리스트|executive\s*travel|camp\s*leader"),
    # ── 마지막: 개발 일반
    ("개발", "소프트웨어·R&D 일반", r"개발자|developer|engineer|엔지니어|programmer|프로그래머|소프트웨어|software|\bSW\b|개발|technical\s*staff|연구원|연구\s*요원|\bR&D\b"),
]

# 제목·직무·직군 어디에도 직무 단서가 없을 때만 쓴다: 여러 직무를 한 공고로 뽑는 경우.
# (규칙 목록에 넣으면 '경력사원 채용' 제목이 회사가 붙인 직무 '백엔드'보다 먼저 걸리므로 따로 둔다)
GENERAL_HIRING = re.compile(
    r"분야별|부문별|각\s*분야|상시\s*채용|수시\s*채용|경력\s*(사원|직원|직|자|채용)|신입\s*(사원|특별|채용)|인턴\s*사원|"
    r"계약직\s*(사원|상시)|입사\s*지원서|internship|채용\s*공고|캠퍼스\s*파트너",
    re.I,
)

# re.ASCII: \b를 영문·숫자 기준으로만 판단 → "MD기획", "QA엔지니어"처럼 한글에 붙은 약어도 잡힌다.
COMPILED = [(g, r, re.compile(p, re.I | re.ASCII)) for g, r, p in RULES]

# "주니어/Junior"는 넣지 않는다: 실제로 "주니어" 공고가 경력 3~4년 이상을 요구하는 경우가 있었다.
ENTRY_TITLE = re.compile(r"신입|인턴|intern|new\s*grad|졸업\s*예정|채용\s*연계", re.I | re.ASCII)
YEARS = re.compile(r"(\d+)\s*(?:~\s*\d+\s*)?년")


@dataclass
class Classification:
    job_group: str
    job_role: str
    classified_by: str  # title / occupation / field / none
    entry_ok: bool  # 신입·인턴·경력무관 지원 가능
    min_years: int | None  # 요구 최소 경력(년). 0 = 신입 가능, None = 정보 없음


def _match(text: str) -> tuple[str, str] | None:
    for group, role, rx in COMPILED:
        if rx.search(text):
            return group, role
    return None


def classify_role(title: str, occupations: list[str], fields: list[str]) -> tuple[str, str, str]:
    # 제목 앞의 [회사/게임명] 꼬리표는 직무와 관계없으니 떼고 본다. 단 [계약직]·[신입] 같은 건 남는다.
    clean = re.sub(r"^\s*(\[[^\]]*\]\s*)+", "", title) or title
    # 꼬리표를 뗀 제목 → 꼬리표 포함 제목([인재풀], [계약직] 등도 정보) → 회사 직무 → 회사 직군 순
    for source, text in (("title", clean), ("title", title), ("occupation", " ".join(occupations)), ("field", " ".join(fields))):
        if text and (hit := _match(text)):
            return hit[0], hit[1], source
    if GENERAL_HIRING.search(title):
        return "기타", "여러 직무 통합 채용", "title"
    return "미분류", "미분류", "none"


def classify_level(title: str, careers: list[str], employments: list[str]) -> tuple[bool, int | None]:
    entry = any(c.startswith(("신입", "경력무관")) for c in careers) or "인턴" in employments or bool(ENTRY_TITLE.search(title))
    if any(c.startswith("경력 ~") for c in careers):  # "경력 ~2년" = 2년 이하 → 신입도 가능
        entry = True
    years = [int(m.group(1)) for c in careers if c.startswith("경력") and (m := YEARS.search(c))]
    if entry:
        return True, 0
    if years:
        return False, min(years)
    if any(c.startswith("경력") for c in careers):
        return False, None  # 경력직인데 연차 정보 없음
    return False, None


def classify(record: dict) -> Classification:
    group, role, by = classify_role(record["title"], record.get("occupations", []), record.get("fields", []))
    entry_ok, min_years = classify_level(record["title"], record.get("careers", []), record.get("employments", []))
    return Classification(group, role, by, entry_ok, min_years)
