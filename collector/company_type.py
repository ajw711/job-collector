"""기업 구분 — 사이트·MCP의 '기업 구분' 필터에 쓴다.

순서대로 정한다.
1. 회사 이름이 IT 서비스(SI) 계열사 → IT서비스(SI)
2. sources.yaml 에서 그 사이트에 type 을 적어 두었으면 그 값 (예: 네이버·카카오 포털 → 테크·플랫폼, 몰로코 → 외국계)
3. 그룹·기업 채용 포털(portal)에서 온 금융 계열사 이름 → 금융
4. 출처 기본값: portal → 대기업·중견, 나머지(그리팅·나인하이어·Greenhouse·Lever) → 테크·플랫폼
"""
from __future__ import annotations

import re

LARGE = "대기업·중견"
SI = "IT서비스(SI)"
FINANCE = "금융"
TECH = "테크·플랫폼"
FOREIGN = "외국계"
TYPES = (LARGE, SI, FINANCE, TECH, FOREIGN)

# 그룹 IT 서비스(SI·ITO) 계열사. 포털 안의 계열사 이름(예: SK주식회사(AX), 한화시스템/ICT)도 여기서 잡는다
SI_RE = re.compile(
    r"현대오토에버|GS\s?ITM|코오롱베니트|동국시스템즈|KB데이타시스템|우리FIS|신세계\s?I&C|LS\s?ITC|BNK시스템|"
    r"한진정보통신|신한DS|아시아나IDT|SK주식회사\s?\(AX\)|SK\s?C&C|CJ올리브네트웍스|두산-?디지털이노베이션|"
    r"한화시스템/ICT|티시스아이티|삼성SDS|kt\s?ds|포스코DX|롯데이노베이트|LG\s?CNS|현대IT&E|농협정보시스템|"
    r"교보DTS|효성ITX|대신정보통신|메타넷",
    re.I,
)
FINANCE_RE = re.compile(r"은행|뱅크|보험|손보|생명|증권|자산운용|캐피탈|카드|금융")


def company_type(source: str, company: str, site_type: str = "") -> str:
    if SI_RE.search(company):
        return SI
    if site_type:
        return site_type
    if source == "portal":
        return FINANCE if FINANCE_RE.search(company) else LARGE
    return TECH
