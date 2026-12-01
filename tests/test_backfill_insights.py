import pytest

from scripts import backfill_insights
from scripts.backfill_insights import candidate, validate


def article(article_id="abc"):
    return {
        "id": article_id,
        "analysis_status": "complete",
        "analysis": {
            "title_ko": "Apollo가 배포 오류를 되돌리는 방법",
            "summary": "Apollo는 배포 후 건강 상태를 확인하고 문제가 생기면 이전 버전으로 되돌립니다.",
            "newsletter": {"closing": "배포가 성공해도 실제 실행 상태를 계속 확인해야 합니다."},
        },
    }


def test_candidate_skips_finished_article():
    item = article()
    assert candidate(item)
    item["analysis"]["newsletter"]["insight"] = "Apollo는 배포 뒤 건강 상태를 확인하고 문제가 생기면 이전 버전으로 되돌립니다."
    assert not candidate(item)


def test_validate_requires_unique_grounded_one_sentence():
    items = [article("a"), article("b")]
    output = {"articles": [
        {"id": "a", "insight": "Apollo는 배포 뒤 건강 상태를 확인하고 문제가 생기면 이전 버전으로 되돌립니다."},
        {"id": "b", "insight": "배포가 성공해도 실제 실행 상태를 계속 확인해야 합니다."},
    ]}
    assert len(validate(items, output)) == 2
    output["articles"][1]["insight"] = output["articles"][0]["insight"]
    with pytest.raises(ValueError, match="differ"):
        validate(items, output)


def test_validate_rejects_new_number():
    output = {"articles": [{
        "id": "a", "insight": "Apollo는 배포 후 확인 시간을 99분으로 줄이고 문제가 생기면 이전 버전으로 되돌립니다."
    }]}
    with pytest.raises(ValueError, match="unsupported number"):
        validate([article("a")], output)


def test_invalid_batch_is_retried_as_smaller_groups(monkeypatch):
    def fake_generate(_client, _model, articles):
        if len(articles) > 1:
            raise ValueError("Bad batch response")
        return {articles[0]["id"]: "검증된 한 문장입니다."}

    monkeypatch.setattr(backfill_insights, "generate", fake_generate)
    assert set(backfill_insights.generate_resilient(None, "model", [article("a"), article("b")])) == {"a", "b"}
