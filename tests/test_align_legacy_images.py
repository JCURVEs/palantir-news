import pytest

from scripts.align_legacy_images import candidate, request_payload, validate_response


def article():
    return {
        "id": "abcdef123456",
        "analysis_status": "complete",
        "analysis": {"summary": "소프트웨어를 개선합니다. 요트에서는 방향을 바꿉니다."},
        "image_url": "https://example.com/cover.png",
        "inline_images": [
            {"url": "https://example.com/cover.png", "section": "Cover"},
            {"url": "https://example.com/software.png", "section": "In software engineering"},
            {"url": "https://example.com/sailing.png", "section": "In sailing"},
        ],
    }


def test_payload_excludes_cover_and_keeps_original_image_indices():
    payload = request_payload([article()])[0]
    assert [item["image_index"] for item in payload["images"]] == [1, 2]
    assert len(payload["sentences"]) == 2


def test_alignment_omits_conflicting_images():
    response = {"articles": [{"id": "abcdef123456", "placements": [
        {"image_index": 1, "paragraph_index": 0},
        {"image_index": 2, "paragraph_index": 1},
    ]}]}
    assert validate_response([article()], response)["abcdef123456"] == response["articles"][0]["placements"]

    response["articles"][0]["placements"][1]["paragraph_index"] = 0
    assert validate_response([article()], response)["abcdef123456"] == []

    response["articles"][0]["placements"][1] = {"image_index": 1, "paragraph_index": 1}
    assert validate_response([article()], response)["abcdef123456"] == []


def test_alignment_rejects_unknown_image_index():
    response = {"articles": [{"id": "abcdef123456", "placements": [
        {"image_index": 0, "paragraph_index": 0},
    ]}]}
    with pytest.raises(ValueError, match="out of range"):
        validate_response([article()], response)


def test_checked_article_is_not_reprocessed():
    item = article()
    assert candidate(item)
    item["legacy_image_placements"] = []
    item["legacy_media_checked_at"] = "2026-12-01T00:00:00Z"
    assert not candidate(item)
