"""직무 분류 테스트. 실제로 헷갈렸던 제목들을 예시로 고정해 둔다."""
import pytest

from collector.classify import classify, classify_level, classify_role


@pytest.mark.parametrize(
    "title, group, role",
    [
        # 기본
        ("[핀다] 백엔드 개발자", "개발", "백엔드"),
        ("Backend Engineer (Runway Platform)", "개발", "백엔드"),
        ("웹 프론트 개발자 (7년 이상)", "개발", "프론트엔드"),
        ("커머스 iOS 개발자 (iOS Developer)", "개발", "모바일"),
        ("Fullstack Engineer (Alpy 솔루션)", "개발", "풀스택"),
        ("SRE/DevOps Engineer", "개발", "DevOps·인프라"),
        ("[핀다] 데이터 분석가", "데이터·AI", "데이터 분석·사이언스"),
        ("Data Engineer (3년 이상)", "데이터·AI", "데이터 엔지니어"),
        ("ML Researcher", "데이터·AI", "AI 리서치"),
        ("[SW] Generative AI Engineer", "데이터·AI", "ML·AI 엔지니어"),
        ("Product Designer(3~7년)", "디자인", "프로덕트 디자인"),
        ("[핀다] 프로덕트 오너", "기획·PM", "PM·PO"),
        ("[운빨존많겜] 게임 기획자", "기획·PM", "서비스·게임 기획"),
        ("글로벌 퍼포먼스 마케터", "마케팅", "마케팅"),
        ("Japan Business Development Manager", "영업·사업", "사업개발·전략"),
        ("[텐바이텐] 오프라인 채널 MD", "MD·커머스", "MD·커머스"),
        ("Talent Pool (Tech/전문연구요원)", "기타", "인재풀·비공고"),
        # 소프트웨어가 아닌 연구개발·엔지니어링이 '개발'로 가던 것
        ("곡물 및 채소 발효 연구개발 (오송, 정규직)", "엔지니어링·R&D(비SW)", "연구개발(식품·화학·바이오 등)"),
        ("[CJ제일제당] 제빵, 베이커리 메뉴 및 프리믹스 제품개발 담당자 경력 채용", "엔지니어링·R&D(비SW)", "연구개발(식품·화학·바이오 등)"),
        ("CJ푸드빌 음성공장 베이커리 생산직 신입사원 모집", "생산·현장", "생산·품질·안전"),
        ("SK온 System평가팀 기술감독직 채용", "엔지니어링·R&D(비SW)", "건설·설비·장비"),
        ("[SK에어코어] C3 PJT 전기/계장 엔지니어", "엔지니어링·R&D(비SW)", "건설·설비·장비"),
        ("[쿠팡풀필먼트서비스] HVAC (냉난방공조) 설계 엔지니어", "엔지니어링·R&D(비SW)", "건설·설비·장비"),
        ("ARM Architecture Engineer", "개발", "소프트웨어·R&D 일반"),
        ("[BGF리테일] 전국 점포개발(SP) 경력사원 상시채용", "영업·사업", "사업개발·전략"),
        ("전기차 충전기 H/W 평가 담당 (3년이상)", "개발", "반도체·하드웨어"),
        ("전기차 충전기 SW/FW 검증 및 시험 자동화 엔지니어", "개발", "임베디드·시스템SW"),
        ("음성 데이터 라벨링(단기 계약직)", "운영·CS", "운영·CS"),
        ("사무 보조 담당자 (1년 계약직, e-Commerce Engineering)", "경영지원", "인사·총무"),
        ("AI Agent Engineer", "데이터·AI", "ML·AI 엔지니어"),
        ("AI Agent TPM (Technical Project Manager)", "기획·PM", "PM·PO"),
        ("Staff Back-end Engineer (GenAI Creative)", "개발", "백엔드"),
        ("[Tech Infra] Staff Database Engineer", "데이터·AI", "데이터 엔지니어"),
        # 미분류였던 것들
        ("[BGF리테일] 경력사원 상시채용", "기타", "여러 직무 통합 채용"),
        ("[Mottrol]각 분야별 경력사원 채용", "기타", "여러 직무 통합 채용"),
        ("BNK부산은행 코어타이머(단시간 텔러) 상시 채용 공고", "운영·CS", "운영·CS"),
        ("현대글로비스 평택국제터미널 보세사 계약직 채용", "생산·현장", "생산·품질·안전"),
        ("[티캐스트] 공시 담당 채용 (팀원급)", "경영지원", "재무·회계·법무"),
        ("신입 조종사(민경력) 모집", "기타", "기타 직무"),
        ("(주)오리온 IT기획 경력직 채용", "기획·PM", "서비스·게임 기획"),
        ("[HK금융파트너스] 교육매니저 채용", "교육", "강사·코칭"),
        ("[커피챗] 핀다 크루와 이야기 나눠보세요", "기타", "인재풀·비공고"),
        ("[티캐스트] 광고 상품 기획 및 판매 전략 담당 채용", "MD·커머스", "MD·커머스"),
        ("Software QA Engineer - Data Analysis and Test Operation", "개발", "QA·테스트"),
        # 실제로 틀렸던 것들 (회귀 방지)
        ("Physical Design Engineer - Backend", "개발", "반도체·하드웨어"),
        ("[HW] NoC (Network-on-Chip) Design Engineer", "개발", "반도체·하드웨어"),
        ("[Business] Developer Community Manager", "마케팅", "마케팅"),  # 'Community' ≠ Unity
        ("[서울] 화물 배차 매니저 신입, 경력 채용", "운영·CS", "운영·CS"),  # '채용' ≠ 인사
        ("Offensive Security Researcher - AI Evaluation", "개발", "보안"),
        ("[SW] SQA (Software Quality Assurance) Engineer", "개발", "QA·테스트"),
        ("HATIV SW Engineer [영등포 오피스]", "개발", "소프트웨어·R&D 일반"),
        ("Growth실 Ad Sales & Account Manager", "영업·사업", "영업·세일즈"),  # 팀 이름 Growth
        ("[SW] NPU (DL) Compiler", "개발", "임베디드·시스템SW"),
        ("리테일 LM - 임대대행 / MD기획 (신입/경력)", "MD·커머스", "MD·커머스"),  # 한글에 붙은 MD
        ("물류센터 자동화 설비 구축 Project Assistant Manager (계약직)", "생산·현장", "생산·품질·안전"),  # Assistant Manager는 직급
        ("[인재풀] 핀다의 다음 여정에 미리 합류하세요", "기타", "인재풀·비공고"),  # 꼬리표에만 정보
        ("가구 직매입 AMD (계약직)", "MD·커머스", "MD·커머스"),
        ("글로벌 가구 소싱 매니저 (계약직)", "MD·커머스", "MD·커머스"),
        # 나인하이어
        ("[로아스] 로봇 기구설계 엔지니어", "개발", "반도체·하드웨어"),
        ("솔루션즈 아키텍트(SA) 및 파트리더(경력)", "영업·사업", "영업·세일즈"),
        ("AI 기획 담당자(경력)", "기획·PM", "서비스·게임 기획"),
        ("지점관리 매니저 (Branch Management)", "운영·CS", "운영·CS"),
        # Greenhouse·Lever (영문 직함)
        ("Director, Product Management (Catalog)", "기획·PM", "PM·PO"),
        ("Senior Principal/Director, Public Relations - Coupang Play", "마케팅", "마케팅"),
        ("[Palworld Mobile] System Designer (3년 이상)", "기획·PM", "서비스·게임 기획"),  # 게임 시스템 기획 ≠ 디자인
        ("Senior/Staff Applied Scientist", "데이터·AI", "데이터 분석·사이언스"),
        ("Rack System Architect", "개발", "반도체·하드웨어"),
        ("[쿠팡] 노무관리 담당자/ER Specialist", "경영지원", "인사·총무"),
        ("Director, Supply Chain Management (Global SCM)", "운영·CS", "운영·CS"),
        ("Director, Financial Planning & Analysis", "경영지원", "재무·회계·법무"),
    ],
)
def test_roles(title, group, role):
    assert classify_role(title, [], [])[:2] == (group, role)


def test_falls_back_to_occupation_then_field():
    assert classify_role("인바운드그룹, Leader", ["Business"], []) == ("영업·사업", "사업개발·전략", "occupation")
    assert classify_role("Leader", [], ["마케팅"]) == ("마케팅", "마케팅", "field")
    assert classify_role("☕️", [], []) == ("미분류", "미분류", "none")


@pytest.mark.parametrize(
    "title, careers, employments, expected",
    [
        ("백엔드 개발자", ["경력 3년+"], ["정규직"], (False, 3)),
        ("백엔드 개발자", ["경력 2~5년", "경력 5년+"], ["정규직"], (False, 2)),
        ("백엔드 개발자", ["경력무관"], ["정규직"], (True, 0)),
        ("ML Engineer Intern", ["경력"], ["인턴"], (True, 0)),
        ("커머스 주니어 프론트엔드 개발자", ["경력 4년+"], ["정규직"], (False, 4)),  # 실제 사례: 주니어 ≠ 신입
        ("콘텐츠 디자이너", ["경력 ~2년"], ["계약직"], (True, 0)),  # 2년 이하
        ("PM", ["경력"], ["정규직"], (False, None)),
        ("PM", [], [], (False, None)),
        ("Software Engineer", ["경력 5년+ (본문)"], [], (False, 5)),  # 본문에서 추정한 연차
        ("Software Engineer", ["신입 가능 (본문)", "경력 2년+ (본문)"], [], (True, 0)),
    ],
)
def test_level(title, careers, employments, expected):
    assert classify_level(title, careers, employments) == expected


def test_classify_record():
    c = classify({"title": "[핀다] 백엔드 개발자", "occupations": ["Tech"], "fields": ["핀다"],
                  "careers": ["신입"], "employments": ["정규직"]})
    assert (c.job_group, c.job_role, c.classified_by, c.entry_ok, c.min_years) == ("개발", "백엔드", "title", True, 0)


def test_general_hiring_only_when_nothing_else_matches():
    # 제목은 '경력사원 채용'뿐이어도 회사가 붙인 직무가 있으면 그걸 따른다
    assert classify_role("2026년 경력사원 채용", ["백엔드 개발"], [])[:2] == ("개발", "백엔드")
    assert classify_role("2026년 경력사원 채용", [], [])[:2] == ("기타", "여러 직무 통합 채용")
