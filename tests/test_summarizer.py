import pytest
import json
from types import SimpleNamespace

from palantir_news.summarizer import build_prompt, normalize_newsletter, validate_analysis


def test_summarize_repairs_only_rejected_insight_once(monkeypatch):
    from palantir_news import summarizer
    paragraph = "Palantir는 여러 시스템의 데이터를 연결해 공통 객체로 정리합니다. 운영팀은 같은 정의를 재사용해 업무별 해석 차이를 줄이고 검증 과정을 남깁니다."
    result = {
        "title_ko": "객체 정의 공유", "summary": paragraph, "easy_explainer": paragraph,
        "category": "데이터 플랫폼", "importance": 6,
        "newsletter": {"dek": "공통 객체를 활용해 여러 팀이 업무를 연결하는 방식입니다.",
            "lead": [paragraph, paragraph], "sections": [
                {"heading": "데이터의 의미를 공통 객체로 연결", "paragraphs": [paragraph]},
                {"heading": "운영팀이 검증 이력을 공유하는 방식", "paragraphs": [paragraph]}],
            "closing": paragraph, "insight": "검증하지 않은 긴 소제목입니다. " * 10},
    }
    fixed = "공통 객체 정의를 재사용하면 여러 팀의 업무 해석 차이를 줄일 수 있습니다."
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        payload = result if len(calls) == 1 else {"insight": fixed}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload, ensure_ascii=False)))])

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(summarizer, "OpenAI", lambda **kwargs: client)
    actual = summarizer.summarize({"body": "Short source."}, api_key="test-key")
    assert len(calls) == 2
    assert actual["newsletter"]["insight"] == fixed
    assert actual["newsletter"]["sections"] == [
        {**section, "source_heading": ""} for section in result["newsletter"]["sections"]
    ]
    assert calls[1]["max_tokens"] == 250


def test_prompt_requests_concrete_mechanism_and_evidence():
    prompt = build_prompt({"title": "Example", "body": "Source detail"})

    assert "어떤 문제를 어떤 방식으로 풀었나" in prompt
    assert "실측 성과와 계획/예상 효과를 구별" in prompt
    assert "Source detail" in prompt
    assert "newsletter" in prompt


def test_prompt_keeps_end_of_long_article():
    prompt = build_prompt({"body": "A" * 13000 + "M" * 8000 + "Z" * 1000})

    assert "[중간 부분 생략]" in prompt
    assert "Z" * 1000 in prompt
    assert "M" * 8000 not in prompt


def test_long_source_rejects_thin_summary():
    article = {"body": "Detailed source evidence. " * 100}
    result = {"summary": "제품을 소개합니다.", "easy_explainer": "실제 사례를 쉽게 설명합니다.", "category": "데이터 플랫폼"}

    with pytest.raises(ValueError, match="too thin"):
        validate_analysis(article, result)


def test_blocked_page_summary_is_rejected_even_if_long():
    article = {"body": "Readable article. " * 100}
    result = {
        "summary": "원문 본문은 접근이 차단되어 확인할 수 없습니다. " * 10,
        "easy_explainer": "실제 사례를 쉽게 설명합니다.",
        "category": "데이터 플랫폼",
    }

    with pytest.raises(ValueError, match="blocked page"):
        validate_analysis(article, result)

    result["summary"] = "원문의 문제와 구현 단계를 구체적으로 설명합니다. " * 10
    result["easy_explainer"] = "원문 본문은 접근이 차단됐습니다."
    with pytest.raises(ValueError, match="blocked page"):
        validate_analysis(article, result)


def test_short_announcement_can_have_concise_grounded_summary():
    article = {"body": "A short factual announcement."}
    result = {
        "summary": "신제품의 공개 일정과 대상 사용자를 설명합니다.",
        "easy_explainer": "제품 공개 사실을 알리는 짧은 글입니다.",
        "category": "기업/파트너십",
    }

    validate_analysis(article, result)


def test_reader_facing_copy_names_palantir_instead_of_the_source_text():
    article = {"body": "A short factual announcement."}
    result = {
        "title_ko": "제품 발표",
        "summary": "원문은 새 제품의 사용 대상을 설명합니다.",
        "easy_explainer": "Palantir가 새 제품을 발표했습니다.",
        "category": "기업/파트너십",
    }
    with pytest.raises(ValueError, match="describe Palantir directly"):
        validate_analysis(article, result)


def test_newsletter_requires_substance_and_known_source_heading():
    article = {"body": "Detailed source evidence. " * 100, "source_headings": ["Implementation"]}
    paragraph = "조직은 데이터와 업무 개념을 연결해 공통 기준을 세웁니다. 여러 애플리케이션이 같은 객체 정의를 재사용해 해석 작업을 줄입니다. " * 5
    result = {
        "summary": paragraph * 2,
        "easy_explainer": paragraph,
        "category": "데이터 플랫폼",
        "newsletter": {
            "dek": "데이터를 업무 개념에 연결하는 방법을 살펴봅니다.",
            "lead": [paragraph, paragraph],
            "highlights": ["조직은 데이터와 업무 개념을 연결해 공통 기준을 세웁니다.", "모델이 근거 없이 만든 문장을 그대로 하이라이트에 넣으면 안 됩니다."],
            "sections": [
                {"heading": "서로 다른 데이터를 같은 객체로 연결", "source_heading": "Implementation", "paragraphs": [paragraph]},
                {"heading": "업무 앱에서 정의를 재사용", "source_heading": "", "paragraphs": [paragraph]},
            ],
            "closing": paragraph,
            "insight": "데이터 정의를 여러 애플리케이션이 공유하면 업무 해석의 차이를 줄일 수 있습니다.",
        },
    }
    with pytest.raises(ValueError, match="Highlights"):
        validate_analysis(article, result)
    result["newsletter"]["highlights"][1] = "여러 애플리케이션이 같은 객체 정의를 재사용해 해석 작업을 줄입니다."
    validate_analysis(article, result)
    result["newsletter"]["insight"] = "이 사례는 데이터 정의를 연결합니다. 현장 결과도 확인해야 합니다."
    with pytest.raises(ValueError, match="insight sentence"):
        validate_analysis(article, result)
    result["newsletter"]["insight"] = "데이터 정의를 여러 애플리케이션이 공유하면 업무 해석의 차이를 줄일 수 있습니다."
    result["newsletter"]["sections"][0]["source_heading"] = "Invented"
    with pytest.raises(ValueError, match="unknown source heading"):
        validate_analysis(article, result)


def test_normalize_newsletter_uses_only_exact_body_sentences():
    newsletter = {
        "lead": ["Palantir는 여러 데이터의 의미를 연결해 공통 기준을 만듭니다. 다른 앱에서도 같은 정의를 재사용하므로 해석이 달라지는 일을 줄입니다.",
                 "운영팀은 바뀐 객체 정의를 한곳에서 관리합니다."],
        "sections": [{"source_heading": "Invented", "paragraphs": ["업무 담당자는 연결된 기록을 확인합니다."]}],
        "closing": "실제 성과 수치는 아직 확인되지 않았습니다.",
        "highlights": ["모델이 새로 만든 문장입니다."],
    }
    normalize_newsletter({"source_headings": ["Real heading"]}, newsletter)
    assert newsletter["sections"][0]["source_heading"] == ""
    assert len(newsletter["highlights"]) == 2
    assert all(sentence in " ".join(newsletter["lead"]) for sentence in newsletter["highlights"])


def test_normalize_newsletter_joins_model_closing_paragraphs():
    newsletter = {
        "lead": ["Palantir는 보안 설정을 확인합니다. 필요한 조치를 안내합니다."],
        "sections": [],
        "closing": ["확인된 부분은 자동화합니다.", "남은 판단은 담당자가 검토해야 합니다."],
    }
    normalize_newsletter({}, newsletter)
    assert newsletter["closing"] == "확인된 부분은 자동화합니다. 남은 판단은 담당자가 검토해야 합니다."


def test_normalize_newsletter_keeps_only_existing_bold_terms():
    newsletter = {
        "lead": ["Security Forge와 Apollo가 배포를 검증합니다."],
        "sections": [], "closing": "검증 결과를 확인합니다.",
        "bold_terms": ["Security Forge", "Apollo", "Security Forge", "없는 기능", "x"],
    }
    normalize_newsletter({}, newsletter)
    assert newsletter["bold_terms"] == ["Security Forge", "Apollo"]


def test_validate_newsletter_rejects_nonstring_closing():
    article = {"body": "short"}
    paragraph = "Palantir는 보안 설정을 확인하고 필요한 조치를 담당자에게 안내합니다."
    result = {
        "summary": "설명", "easy_explainer": "설명", "category": "보안/거버넌스",
        "newsletter": {
            "dek": "보안 설정을 검토하는 과정을 설명합니다.",
            "lead": [paragraph, paragraph],
            "sections": [
                {"heading": "설정을 자동으로 검사하는 방식", "paragraphs": [paragraph]},
                {"heading": "담당자에게 필요한 후속 조치", "paragraphs": [paragraph]},
            ],
            "closing": [paragraph, paragraph],
        },
    }
    with pytest.raises(ValueError, match="closing paragraph"):
        validate_analysis(article, result)
