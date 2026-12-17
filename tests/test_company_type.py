import pytest

from collector.company_type import FINANCE, FOREIGN, LARGE, SI, TECH, company_type
from collector.run import load_sources


@pytest.mark.parametrize("source,company,site_type,expected", [
    ("portal", "SK주식회사(AX)", "", SI),
    ("portal", "CJ올리브네트웍스", "", SI),
    ("portal", "한화시스템/ICT", "", SI),
    ("portal", "한화시스템/방산", "", LARGE),
    ("greeting", "현대오토에버", "", SI),
    ("ninehire", "우리FIS", "", SI),
    ("portal", "신한은행", "", FINANCE),
    ("portal", "한화투자증권", "", FINANCE),
    ("portal", "케이뱅크", "", FINANCE),
    ("portal", "SK하이닉스", "", LARGE),
    ("portal", "카카오페이", TECH, TECH),
    ("greenhouse", "몰로코", FOREIGN, FOREIGN),
    ("greeting", "당근", "", TECH),
    ("greeting", "핀다", "", TECH),
])
def test_company_type(source, company, site_type, expected):
    assert company_type(source, company, site_type) == expected


def test_sources_type_is_validated():
    with pytest.raises(ValueError):
        load_sources({"lever": [{"company": "x", "slug": "x", "type": "엉뚱함"}]})
    s = load_sources({"lever": [{"company": "x", "slug": "x", "type": FOREIGN}]})
    assert s[0]["type"] == FOREIGN


def test_real_sources_load():
    import yaml
    sites = load_sources(yaml.safe_load(open("sources.yaml", encoding="utf-8")))
    types = {s["company"]: s.get("type") for s in sites}
    assert types["네이버"] == TECH and types["몰로코"] == FOREIGN and types["SK그룹"] is None
