from scripts import shorten_insights
from scripts.shorten_insights import candidate


def test_only_long_newsletter_insights_need_shortening():
    article = {
        "analysis_status": "complete",
        "analysis": {"newsletter": {"insight": "가" * 61}},
    }
    assert candidate(article)
    article["analysis"]["newsletter"]["insight"] = "가" * 60
    assert not candidate(article)


def test_single_article_retries_invalid_length(monkeypatch):
    calls = []

    def fake_generate(_client, _model, _articles):
        calls.append(1)
        if len(calls) == 1:
            raise ValueError("Insight must be one concise line")
        return {"a": "짧은 결론입니다."}

    monkeypatch.setattr(shorten_insights, "generate", fake_generate)
    assert shorten_insights.generate_resilient(None, "model", [{"id": "a"}])["a"] == "짧은 결론입니다."
    assert len(calls) == 2


def test_stubborn_article_is_left_for_manual_review(monkeypatch):
    def fake_generate(_client, _model, _articles):
        raise ValueError("Insight must be one concise line")

    monkeypatch.setattr(shorten_insights, "generate", fake_generate)
    assert shorten_insights.generate_resilient(None, "model", [{"id": "a"}]) == {"a": None}


def test_rate_limit_delay_uses_server_retry_hint():
    class RateLimitHint:
        def __str__(self):
            return "Please try again in 2m3.5s"

    assert shorten_insights._rate_limit_delay(RateLimitHint()) == 125.5
