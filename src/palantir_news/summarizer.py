"""Generate grounded Korean editorial summaries with Groq's free API tier."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from openai import OpenAI
from .evidence import source_schedules, validate_evidence


DEFAULT_MODEL = "qwen/qwen3.8-27b"
ANALYSIS_VERSION = 6
CATEGORIES = (
    "AI/에이전트",
    "데이터 플랫폼",
    "국방/공공",
    "산업 적용",
    "엔지니어링",
    "보안/거버넌스",
    "기업/파트너십",
)
UNREADABLE_SUMMARY_MARKERS = (
    "CAPTCHA",
    "보안 인증 페이지",
    "보안 검증 페이지",
    "원문 본문",
)


def normalize_newsletter(article: dict[str, Any], newsletter: dict[str, Any]) -> None:
    """Anchor optional emphasis and image links to text the model actually wrote."""
    closing = newsletter.get("closing")
    if isinstance(closing, list) and all(isinstance(part, str) for part in closing):
        newsletter["closing"] = " ".join(part.strip() for part in closing if part.strip())
    allowed_headings = set(article.get("source_headings") or [])
    sections = newsletter.get("sections") or []
    for section in sections:
        if isinstance(section, dict) and section.get("source_heading") not in allowed_headings:
            section["source_heading"] = ""
    paragraphs = (newsletter.get("lead") or []) + [
        paragraph for section in sections if isinstance(section, dict)
        for paragraph in (section.get("paragraphs") or [])
    ] + [newsletter.get("closing") or ""]
    candidates = []
    for paragraph in paragraphs:
        if not isinstance(paragraph, str):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", paragraph.strip()):
            sentence = sentence.strip()
            if 30 <= len(sentence) <= 180 and sentence.endswith((".", "?", "!")) and sentence not in candidates:
                candidates.append(sentence)
    requested = newsletter.get("highlights") or []
    selected = [sentence for sentence in requested if sentence in candidates]
    selected = list(dict.fromkeys(selected))[:3]
    for sentence in candidates:
        if len(selected) >= 2:
            break
        if sentence not in selected:
            selected.append(sentence)
    newsletter["highlights"] = selected
    requested_terms = newsletter.get("bold_terms")
    text = " ".join(paragraph for paragraph in paragraphs if isinstance(paragraph, str))
    newsletter["bold_terms"] = list(dict.fromkeys(
        term.strip() for term in requested_terms
        if isinstance(term, str) and 2 <= len(term.strip()) <= 50
        and term.strip() in text
    ))[:6] if isinstance(requested_terms, list) else []


def validate_analysis(article: dict[str, Any], result: dict[str, Any]) -> None:
    """Keep thin or source-blocked output out of the published archive."""
    summary = str(result.get("summary", "")).strip()
    easy = str(result.get("easy_explainer", "")).strip()
    body_length = len(str(article.get("body", "")).strip())
    if not summary or not easy or result.get("category") not in CATEGORIES:
        raise ValueError("Analysis is missing required Korean content or category")
    if body_length >= 1500 and len(summary) < 220:
        raise ValueError("Summary is too thin for the available source article")
    if any(marker in text for text in (summary, easy) for marker in UNREADABLE_SUMMARY_MARKERS):
        raise ValueError("Summary describes a blocked page instead of the article")
    visible_text = [str(result.get("title_ko", "")), summary, easy]
    points = result.get("key_points")
    if points is not None and (not isinstance(points, list) or not 2 <= len(points) <= 5 or any(not isinstance(point, str) or len(point.strip()) < 20 for point in points)):
        raise ValueError("Key points must contain 2-5 substantive Korean facts")
    newsletter = result.get("newsletter")
    if newsletter is not None:
        validate_evidence(article, newsletter)
        visible_text.append(json.dumps(newsletter, ensure_ascii=False))
        if not isinstance(newsletter, dict) or len(str(newsletter.get("dek", "")).strip()) < 20:
            raise ValueError("Newsletter is missing its subtitle")
        lead = newsletter.get("lead")
        sections = newsletter.get("sections")
        if not isinstance(lead, list) or len(lead) != 2 or any(not isinstance(p, str) or len(p.strip()) < 40 for p in lead):
            raise ValueError("Newsletter needs two substantive lead paragraphs")
        if not isinstance(sections, list) or not 2 <= len(sections) <= 5:
            raise ValueError("Newsletter needs 2-5 sections")
        for section in sections:
            paragraphs = section.get("paragraphs") if isinstance(section, dict) else None
            if not isinstance(section, dict) or len(str(section.get("heading", "")).strip()) < 8 or not isinstance(paragraphs, list) or not 1 <= len(paragraphs) <= 3 or any(not isinstance(p, str) or len(p.strip()) < 40 for p in paragraphs):
                raise ValueError("Newsletter section is missing a specific heading or supporting detail")
            source_heading = section.get("source_heading") or ""
            if source_heading and source_heading not in (article.get("source_headings") or []):
                raise ValueError("Newsletter references an unknown source heading")
        if not isinstance(newsletter.get("closing"), str) or len(newsletter["closing"].strip()) < 40:
            raise ValueError("Newsletter needs a grounded closing paragraph")
        insight = newsletter.get("insight")
        if not isinstance(insight, str) or not 25 <= len(insight.strip()) <= 60 or len(re.split(r"(?<=[.!?])\s+", insight.strip())) != 1 or not insight.strip().endswith((".", "?", "!")):
            raise ValueError("Newsletter needs one concise insight sentence")
        highlights = newsletter.get("highlights")
        paragraphs = lead + [paragraph for section in sections for paragraph in section["paragraphs"]] + [newsletter["closing"]]
        if not isinstance(highlights, list) or not 2 <= len(highlights) <= 3 or any(
            not isinstance(sentence, str)
            or not 30 <= len(sentence.strip()) <= 180
            or not sentence.strip().endswith((".", "?", "!"))
            or not any(sentence in paragraph for paragraph in paragraphs)
            for sentence in highlights
        ) or len(set(highlights)) != len(highlights):
            raise ValueError("Highlights must repeat 2-3 distinct sentences from the newsletter")
        bold_terms = newsletter.get("bold_terms", [])
        if not isinstance(bold_terms, list) or any(
            not isinstance(term, str) or not 2 <= len(term) <= 50
            or not any(term in paragraph for paragraph in paragraphs)
            for term in bold_terms
        ):
            raise ValueError("Bold terms must appear verbatim in the newsletter")
        newsletter_length = sum(len(p) for p in lead) + sum(len(p) for section in sections for p in section["paragraphs"]) + len(newsletter["closing"])
        if body_length >= 1500 and newsletter_length < 800:
            raise ValueError("Newsletter is too thin for the available source article")
        if any(marker in json.dumps(newsletter, ensure_ascii=False) for marker in UNREADABLE_SUMMARY_MARKERS):
            raise ValueError("Newsletter describes a blocked page instead of the article")
    if any("원문" in text for text in visible_text):
        raise ValueError("Reader-facing copy must describe Palantir directly")


def build_prompt(article: dict[str, Any]) -> str:
    """Build a source-grounded prompt that preserves the article's concrete details."""
    body = str(article.get("body", ""))
    if len(body) > 18000:
        body = body[:12000] + "\n[중간 부분 생략]\n" + body[-6000:]
    return f"""너는 Palantir 기술 및 산업 콘텐츠 전문 에디터다.
아래 Palantir 공식 블로그 글만 근거로 한국어 아카이브 항목을 작성하라.
독자는 '무엇을 발표했나'보다 '어떤 문제를 어떤 방식으로 풀었나'를 알고 싶어 한다.

요약 작성 기준:
- Palantir가 설명한 핵심 메커니즘이나 업무 흐름을 구체적으로 설명하라. 제품명과 장점만 나열하지 마라.
- 글에 있는 사례, 입력 데이터, 처리 단계, 사용 주체, 수치 중 중요한 것을 골라 포함하라.
- 실측 성과와 계획/예상 효과를 구별하라. 수치가 없으면 성과를 정량화하거나 달성했다고 쓰지 마라.
- 기술적 제약, 아직 검증되지 않은 부분, 다음 단계가 중요하면 함께 적어라.
- Palantir가 제시하지 않은 숫자, 제품 기능, 성과, 해석을 만들지 마라. 정보가 부족하면 부족한 범위만 설명하라.
- 독자가 바로 내용을 이해하게 써라. '원문', '이 글은', '기사에서는'처럼 글 자체를 설명하는 표현 대신 'Palantir는' 등 실제 주체와 행동을 밝혀라.
- '혁신', '극대화', '변혁' 같은 홍보 문구와 '이 글은 ~를 다룹니다' 같은 메타 설명을 피하라.
- 요약은 서로 다른 사실을 담은 5~7문장으로 작성하되, 짧은 발표를 억지로 늘리지 마라.
- 쉬운 설명은 추상적 비유 대신 Palantir가 소개한 사례를 일상어로 풀어라. 요약에 없는 성과를 덧붙이지 마라.
- 뉴스레터 본문은 도입 2문단, 구체적 소제목 2~5개와 각각 1~3문단, 마무리 1문단으로 쓴다.
- 제목은 근거가 있을 때 질문형이나 대비형으로 쓰고, 부제는 무엇을 어떻게 살피는지 한 문장으로 적는다.
- 도입 첫 문단에서 실제 문제나 장면을 제시하고, 둘째 문단에서 이 글의 핵심 질문과 취재 출처를 밝힌다.
- 소제목에는 그 절에서 설명할 내용이 드러나야 한다. '핵심 기술', '의미와 전망' 같은 빈 제목을 피하라.
- 기술 용어 옆에는 쉬운 풀이를 붙이고, 메커니즘과 Palantir가 소개한 사례를 문단으로 연결한다. 목록만 나열하지 마라.
- 마무리는 검증된 의미와 아직 확인되지 않은 범위를 구분한다. 근거 없이 미래 성과를 예언하지 마라.
- 마지막 소제목은 글마다 다른, 구체적이고 근거 있는 한 문장(25~60자)으로 쓴다. 기사 내용의 작동 방식이나 실무적 의미를 짚고, 일반적인 교훈이나 본문 재진술로 끝내지 마라. 한 문장만 쓰고 새 사실이나 숫자를 추가하지 마라.
- 본문에서 노란색으로 강조할 핵심 문장 2~3개를 고른다. 별도의 상단 강조 목록은 만들지 않는다. 반드시 네가 쓴 도입·본문·마무리에 이미 등장한 완전한 문장을 글자 하나 바꾸지 말고 그대로 복사하라. 새로운 주장을 추가하지 마라.
- 노란색 문장과 겹치지 않는 제품명·기술명·구현 개념 3~6개를 bold_terms로 고른다. 도입·본문·마무리에 실제 등장하는 짧은 표현을 글자 하나 바꾸지 말고 복사하라. 너무 일반적인 단어는 피하라.
- Palantir 글이 인터뷰가 아니면 문답, 직접 인용, 가상의 인물을 만들지 마라. 글을 길게 번역하거나 베끼지 말고 독자적인 한국어 해설로 재구성하라.
- 이미지의 내용을 보지 못했으므로 이미지를 해석하지 마라. source_heading은 아래 제공된 소제목과 정확히 일치할 때만 넣어라.
- 핵심 일정·단계·역할 비교·수치·조건은 문단으로 뭉개거나 생략하지 말고 해당 설명 절의 evidence에 표 또는 타임라인으로 담아라. 장식용 도표나 근거 없는 점수·차트는 만들지 마라.
- 아래 '보존할 일정'이 있으면 각 schedule의 모든 시간과 업무를 빠짐없이 같은 순서로 timeline에 담아라. 여러 역할의 일정을 합치지 말고 각각 source_id를 연결하라. 첫 열은 제공된 time을 그대로 쓰고, 업무는 짧은 한국어로 재서술하라. 사례 시간표를 전사 표준 근무표로 일반화하지 마라.
- 시간표가 아닌 비교·수치 표는 table 또는 comparison으로 만들고 source_excerpt에 각 표를 뒷받침하는 실제 본문 구절을 정확히 복사하라. 날짜·단위·실측/계획 구분과 중요한 제한 조건을 보존하라. 표가 불필요하면 evidence는 빈 배열로 둔다.
- evidence 항목의 형식은 kind, title, columns(2~4개 문자열), rows(열 수와 같은 문자열 배열들), note다. timeline에는 source_id를, table/comparison에는 source_excerpt를 추가한다. 열 제목은 실제 비교 기준으로 쓰고 근거에 없는 수치를 계산하거나 만들지 마라.
- 다음 규칙은 모든 신규 글과 과거 글 재작성에 동일하게 적용한다. 일정·마일스톤은 timeline, 순서가 있는 구현/운영 절차는 steps, 역할/제품/선택지의 차이는 comparison, 성과·수치·조건·제약은 table로 표현한다. 관련 설명 바로 아래에 배치하고 도표를 맨 끝에 몰아넣지 마라.
- 아래 '보존할 구조 자료'는 source_id로 연결하여 각각 빠짐없이 표로 담는다. table은 행과 수치·단위를 보존하고, steps는 모든 단계와 순서를 보존한다. 구조 자료에 없는 다른 표는 source_excerpt로 증명한다. 구조 자료가 없는 단순 소식은 문단만으로 충분하며 표나 수치를 만들어 넣지 않는다.

제목: {article.get('title', '')}
발행일: {article.get('published_at', '')}
Palantir 소개 문구: {article.get('description', '')}
글의 소제목: {json.dumps(article.get('source_headings') or [], ensure_ascii=False)}
보존할 일정 (본문이 잘려도 반드시 유지): {json.dumps(source_schedules(article), ensure_ascii=False)}
보존할 구조 자료 (본문이 잘려도 반드시 유지): {json.dumps(article.get('source_structures') or [], ensure_ascii=False)}
Palantir 블로그 내용:
{body}

JSON 객체 하나만 반환하라:
{{
  "title_ko": "자연스럽고 사실적인 한국어 제목",
  "summary": "문제, 작동 방식, Palantir의 사례와 근거, 확인된 결과 또는 남은 과제를 담은 한국어 요약",
  "newsletter": {{
    "dek": "기술 주제와 독자가 얻을 관점을 담은 한 문장 부제",
    "lead": ["문제나 장면을 보여주는 2~3문장", "핵심 질문과 Palantir의 발표 맥락을 알려주는 2~3문장"],
    "highlights": ["도입이나 본문에서 그대로 복사한 핵심 문장 1", "본문에서 그대로 복사한 핵심 문장 2"],
    "bold_terms": ["하이라이트 문장 밖에 있는 실제 제품명 또는 기술 용어 1", "핵심 구현 용어 2", "중요한 수치나 개념 3"],
    "sections": [
      {{"heading": "내용이 드러나는 구체적 소제목", "source_heading": "제공된 소제목과 일치하는 값 또는 빈 문자열", "paragraphs": ["Palantir 발표에 근거한 2~3문장", "작동 방식이나 사례를 풀어주는 2~3문장"], "evidence": []}}
    ],
    "closing": "확인된 의미와 남은 한계를 구분하는 2~3문장",
    "insight": "이 글만의 결론을 구체적으로 담은 25~60자의 한 문장 소제목"
  }},
  "easy_explainer": "Palantir가 소개한 사례를 바탕으로 비전문가도 이해할 수 있게 쓴 1~2문장",
  "category": "{('|'.join(CATEGORIES))} 중 하나",
  "importance": 1부터 10 사이 정수
}}
"""


def summarize(article: dict[str, Any], api_key: str | None = None, model: str | None = None) -> dict[str, Any]:
    """Analyze one article through Groq's OpenAI-compatible endpoint."""
    key = api_key or os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not configured")
    client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1", max_retries=0)
    response = client.chat.completions.create(
        model=model or os.getenv("GROQ_MODEL", DEFAULT_MODEL),
        messages=[{"role": "user", "content": build_prompt(article)}],
        response_format={"type": "json_object"},
        temperature=0.2,
        max_tokens=6500,
    )
    result = json.loads(response.choices[0].message.content or "{}")
    required = {"title_ko", "summary", "newsletter", "easy_explainer", "category", "importance"}
    if not required.issubset(result):
        raise ValueError(f"Incomplete analysis response: {required - set(result)}")
    result["importance"] = max(1, min(10, int(result["importance"])))
    if isinstance(result.get("newsletter"), dict):
        normalize_newsletter(article, result["newsletter"])
    try:
        validate_analysis(article, result)
    except ValueError as error:
        if "concise insight sentence" not in str(error):
            raise
        # Repair only the rejected field; keep reviewed facts and tables intact.
        repair = client.chat.completions.create(
            model=model or os.getenv("GROQ_MODEL", DEFAULT_MODEL),
            messages=[{"role": "user", "content": (
                "아래 내용의 마지막 소제목만 한국어 한 문장으로 고쳐라. 공백 포함 30~45자, 마침표로 끝내라. "
                "새 사실·숫자를 추가하지 말고 일반적인 교훈도 쓰지 마라. JSON {\"insight\":\"문장\"}만 반환하라.\n"
                + json.dumps({"summary": result["summary"], "closing": result["newsletter"]["closing"]}, ensure_ascii=False)
            )}],
            response_format={"type": "json_object"}, temperature=0.1, max_tokens=250,
        )
        result["newsletter"]["insight"] = json.loads(repair.choices[0].message.content or "{}").get("insight", "")
        validate_analysis(article, result)
    return result
