"""공고 본문에서 요구 경력 추정 (Greenhouse·Lever처럼 경력이 구조화돼 있지 않은 곳용).

- '자격 요건' 같은 **필수 조건 구역만** 읽는다. '우대 사항'의 연차는 무시한다.
- 그런 구역을 못 찾으면 추정하지 않는다 (틀린 값보다 빈 값이 낫다).
- 결과는 '경력 3년+ (본문)'처럼 표시해 그리팅의 구조화된 값과 구분한다.
- 본문은 저장하지 않는다. 연차만 뽑고 버린다.
"""
from __future__ import annotations

import html as html_lib
import re

REQ_START = re.compile(
    r"자격\s*요건|지원\s*자격|필수\s*(요건|조건|자격)|자격\s*사항|필요한\s*(경력|역량|경험)|이런\s*분과|이런\s*분을\s*찾|"
    r"minimum\s*qualifications|basic\s*qualifications|required\s*qualifications|qualifications|requirements|"
    r"what\s*you(?:'|’)?ll\s*need|what\s*we(?:'|’)?re\s*looking\s*for|who\s*you\s*are|you\s*have|must\s*have|"
    r"必要な(経験|スキル)|応募資格|必須",
    re.I,
)
REQ_END = re.compile(
    r"우대\s*(사항|요건|조건)|이런\s*분이면\s*더|preferred|nice[\s-]*to[\s-]*have|\bbonus\b|"
    r"전형\s*(절차|과정)|채용\s*(절차|과정)|혜택|복지|benefits|perks|근무\s*(조건|환경)|"
    r"about\s*(us|the\s*company)|hiring\s*process|interview\s*process|望ましい|歓迎",
    re.I,
)
YEARS = [
    re.compile(r"(?<!\d)(\d{1,2})\s*(?:[~\-–]\s*\d{1,2}\s*)?년\s*(?:이상|차|\+)"),
    re.compile(r"경력\s*(\d{1,2})\s*년"),
    re.compile(r"(?<!\d)(\d{1,2})\s*(?:[~\-–]\s*\d{1,2})?\s*\+?\s*(?:or\s*more\s*)?years?", re.I),
    re.compile(r"(\d{1,2})\s*年以上"),
]
ENTRY = re.compile(r"신입|경력\s*무관|new\s*grad|entry[\s-]*level|no\s*experience\s*(required|necessary)|未経験", re.I)


def html_to_text(h: str) -> str:
    # Greenhouse content는 HTML이 한 번 더 escape돼 있어 두 번 푼다.
    t = html_lib.unescape(html_lib.unescape(h or ""))
    t = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"[ \t\xa0]+", " ", t)


def requirement_section(text: str) -> str:
    """'자격 요건'부터 '우대 사항/전형 절차' 전까지. 못 찾으면 빈 문자열."""
    m = REQ_START.search(text)
    if not m:
        return ""
    rest = text[m.end():]
    end = REQ_END.search(rest)
    return rest[: end.start()] if end else rest[:1500]


def infer_careers(title: str, requirement_text: str) -> list[str]:
    """제목과 필수 조건 구역에서 경력 조건 라벨을 만든다."""
    labels: list[str] = []
    if ENTRY.search(title) or ENTRY.search(requirement_text):
        labels.append("신입 가능 (본문)")
    years = [
        int(m.group(1))
        for text in (title, requirement_text)
        for rx in YEARS
        for m in rx.finditer(text)
        if 0 < int(m.group(1)) <= 20
    ]
    if years:
        labels.append(f"경력 {min(years)}년+ (본문)")
    return labels
