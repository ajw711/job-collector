"""공고 본문에서 기술 태그를 뽑는다.

- 본문은 저장하지 않는다. 정해 둔 기술 이름(태그)만 뽑고 버린다.
- skills: 우대 사항을 뺀 본문(주요 업무·자격 요건 등)에 나온 기술
- skills_pref: 우대 사항에만 나온 기술
- 결과가 None이면 '아직 본문을 못 읽음', 빈 목록이면 '읽었지만 해당 기술 없음'.
"""
from __future__ import annotations

import re

from collector.experience import html_to_text

# (표시 이름, 정규식). 대소문자 무시는 아래에서 따로 정한다.
SKILLS: list[tuple[str, str]] = [
    # 언어
    ("Java", r"\bJava\b(?!\s*Script)|자바(?!\s*스크립트)"),
    ("Kotlin", r"\bKotlin\b|코틀린"),
    # 'Go Further Together' 같은 문구가 많아 언어 목록 안(쉼표·슬래시 옆)이나 '언어/기반' 앞에 올 때만
    ("Go", r"Golang|\bGo\s*(언어|lang|기반|개발|로\b)|(?<=[,/(·]\s)Go\b|(?<=[,/(·])Go\b|\bGo(?=\s*[,/)·]|\s+(or|and|및|또는|등)\b)"),
    ("Python", r"\bPython\b|파이썬"),
    ("TypeScript", r"\bTypeScript\b|타입스크립트"),
    ("JavaScript", r"\bJavaScript\b|자바스크립트"),
    ("C++", r"C\+\+"),
    ("C#", r"C#"),
    ("Rust", r"\bRust\b"),
    ("Scala", r"\bScala\b"),
    ("PHP", r"\bPHP\b"),
    ("Ruby", r"\bRuby\b|\bRails\b"),
    ("Swift", r"\bSwift\b"),
    ("Dart", r"\bDart\b"),
    ("SQL", r"\bSQL\b"),
    # 프레임워크
    ("Spring", r"\bSpring\b|스프링"),
    ("JPA", r"\bJPA\b|Hibernate"),
    ("Node.js", r"Node\.?js|NestJS|Express\.js"),
    ("Django", r"\bDjango\b"),
    ("FastAPI", r"FastAPI"),
    ("React", r"\bReact\b(?!\s*Native)|리액트"),
    ("React Native", r"React\s*Native"),
    ("Vue", r"\bVue(\.js)?\b"),
    ("Next.js", r"Next\.?js"),
    ("Flutter", r"\bFlutter\b|플러터"),
    ("Android", r"\bAndroid\b|안드로이드"),
    ("iOS", r"\biOS\b"),
    ("Unity", r"\bUnity\b|유니티"),
    ("Unreal", r"\bUnreal\b|언리얼"),
    # 데이터 저장소·메시징
    ("MySQL", r"MySQL|MariaDB"),
    ("PostgreSQL", r"PostgreSQL|Postgres"),
    ("Oracle", r"\bOracle\b|오라클"),
    ("MongoDB", r"MongoDB|몽고\s*DB"),
    ("Redis", r"\bRedis\b|레디스"),
    ("Elasticsearch", r"Elastic\s*search|OpenSearch|\bELK\b"),
    ("Kafka", r"\bKafka\b|카프카"),
    ("RabbitMQ", r"RabbitMQ"),
    ("NATS", r"\bNATS\b"),
    ("gRPC", r"\bgRPC\b"),
    ("GraphQL", r"GraphQL"),
    ("Vector DB", r"vector\s*(DB|database|store|search)|벡터\s*(DB|데이터베이스|검색)|Milvus|Pinecone|pgvector|Qdrant|Weaviate"),
    # 인프라·운영
    ("Linux", r"\bLinux\b|리눅스"),
    ("Docker", r"\bDocker\b|도커|컨테이너\s*(기반|환경|기술|오케스트레이션|이미지|플랫폼)"),
    ("Kubernetes", r"Kubernetes|\bK8s\b|쿠버네티스|\bEKS\b|\bGKE\b|\bAKS\b|OpenShift"),
    ("Helm", r"\bHelm\b"),
    ("Terraform", r"Terraform|\bIaC\b"),
    ("Ansible", r"\bAnsible\b"),
    ("ArgoCD", r"Argo\s*CD|\bArgo\b"),
    ("CI/CD", r"CI\s*/\s*CD|Jenkins|GitHub\s*Actions|GitLab\s*CI"),
    ("AWS", r"\bAWS\b|Amazon\s*Web\s*Services"),
    ("GCP", r"\bGCP\b|Google\s*Cloud"),
    ("Azure", r"\bAzure\b"),
    ("Nginx", r"\bNginx\b"),
    ("Prometheus", r"Prometheus"),
    ("Grafana", r"Grafana"),
    ("Datadog", r"Datadog"),
    ("OpenTelemetry", r"OpenTelemetry|\bOTel\b"),
    ("MSA", r"\bMSA\b|micro\s*-?services?|마이크로\s*서비스"),
    # 데이터·AI
    ("Spark", r"\bSpark\b"),
    ("Airflow", r"\bAirflow\b"),
    ("Hadoop", r"Hadoop|\bHive\b"),
    ("Flink", r"\bFlink\b"),
    ("BigQuery", r"BigQuery"),
    ("Snowflake", r"Snowflake"),
    ("dbt", r"\bdbt\b"),
    ("PyTorch", r"PyTorch"),
    ("TensorFlow", r"TensorFlow"),
    ("CUDA", r"\bCUDA\b"),
    ("LLM", r"\bLLMs?\b|대규모\s*언어\s*모델|대형\s*언어\s*모델"),
    ("RAG", r"\bRAG\b"),
    ("LangChain", r"LangChain|LangGraph|LlamaIndex"),
    ("AI Agent", r"AI\s*agents?|agentic|AI\s*에이전트|에이전틱|(멀티|LLM)\s*에이전트|에이전트\s*(개발|시스템|오케스트레이션|설계|프레임워크)"),
    ("MLOps", r"MLOps|LLMOps|Kubeflow|MLflow"),
    # 기타
    ("SAP", r"\bSAP\b"),
]
# Go·C# 같은 짧은 이름은 대소문자를 구분해야 오탐이 적다
# 'react quickly', 'spring', 'unity', 'at the helm' 같은 일반 영어 단어와 겹치는 이름도 대소문자를 구분한다
CASE_SENSITIVE = {"Go", "SQL", "Swift", "Rust", "Dart", "Ruby", "Scala", "NATS", "MSA", "RAG", "SAP", "Spark",
                  "ArgoCD", "React", "Spring", "Unity", "Helm", "Hadoop", "Airflow", "Flink", "iOS"}
COMPILED = [
    (name, re.compile(rx, 0 if name in CASE_SENSITIVE else re.I))
    for name, rx in SKILLS
]

PREF_START = re.compile(r"우대\s*(사항|요건|조건)|이런\s*분이면\s*더|preferred|nice[\s-]*to[\s-]*have|\bbonus\b|plus\s*point|歓迎", re.I)
PREF_END = re.compile(
    r"전형\s*(절차|과정)|채용\s*(절차|과정)|혜택|복지|benefits|perks|근무\s*(조건|환경)|about\s*(us|the\s*company)|"
    r"hiring\s*process|interview\s*process|참고\s*사항|기타\s*사항|지원\s*방법",
    re.I,
)


def find(text: str) -> list[str]:
    return [name for name, rx in COMPILED if rx.search(text)]


def split_preferred(text: str) -> tuple[str, str]:
    """(우대 사항을 뺀 본문, 우대 사항)"""
    m = PREF_START.search(text)
    if not m:
        return text, ""
    rest = text[m.end():]
    end = PREF_END.search(rest)
    pref = rest[: end.start()] if end else rest
    main = text[: m.start()] + (rest[end.start():] if end else "")
    return main, pref


def extract(body: str, is_html: bool = True) -> tuple[list[str], list[str]]:
    """본문 → (skills, skills_pref)"""
    text = html_to_text(body) if is_html else body
    main, pref = split_preferred(text)
    required = find(main)
    preferred = [s for s in find(pref) if s not in required]
    return required, preferred
