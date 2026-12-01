"""Match legacy article images to Korean summary sentences without guessing image content."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from openai import OpenAI, RateLimitError

from palantir_news.archive import _summary_paragraphs, rebuild_archives
from palantir_news.cli import load_index, save_index
from palantir_news.summarizer import DEFAULT_MODEL


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "data" / "articles.jsonl"


def candidate(article: dict) -> bool:
    return (
        article.get("analysis_status") == "complete"
        and not (article.get("analysis") or {}).get("newsletter")
        and bool(article.get("inline_images"))
        and "legacy_media_checked_at" not in article
    )


def request_payload(articles: list[dict]) -> list[dict]:
    return [
        {
            "id": article["id"],
            "sentences": _summary_paragraphs(article["analysis"]["summary"]),
            "images": [
                {"image_index": index, "source_section": image.get("section") or "", "caption": image.get("caption") or ""}
                for index, image in enumerate(article["inline_images"])
                if image.get("url") and image["url"] != article.get("image_url")
            ],
        }
        for article in articles
    ]


def validate_response(articles: list[dict], response: dict) -> dict[str, list[dict[str, int]]]:
    if not isinstance(response.get("articles"), list):
        raise ValueError("Missing articles in image alignment response")
    by_id = {item["id"]: item for item in request_payload(articles)}
    aligned = {}
    for result in response["articles"]:
        if not isinstance(result, dict) or result.get("id") not in by_id:
            raise ValueError("Unknown article in image alignment response")
        article_id = result["id"]
        if article_id in aligned or not isinstance(result.get("placements"), list):
            raise ValueError("Duplicate article or missing placements")
        source = by_id[article_id]
        allowed = {image["image_index"] for image in source["images"]}
        placements = []
        for match in result["placements"]:
            if not isinstance(match, dict):
                raise ValueError("Invalid placement")
            image_index = match.get("image_index")
            paragraph_index = match.get("paragraph_index")
            if type(image_index) is not int or type(paragraph_index) is not int:
                raise ValueError("Placement indices must be integers")
            if image_index not in allowed or not 0 <= paragraph_index < len(source["sentences"]):
                raise ValueError("Placement index is out of range")
            placements.append({"image_index": image_index, "paragraph_index": paragraph_index})
        image_counts = Counter(item["image_index"] for item in placements)
        sentence_counts = Counter(item["paragraph_index"] for item in placements)
        unambiguous = [
            item for item in placements
            if image_counts[item["image_index"]] == 1 and sentence_counts[item["paragraph_index"]] == 1
        ]
        aligned[article_id] = sorted(unambiguous[:3], key=lambda item: item["paragraph_index"])
    if set(aligned) != set(by_id):
        raise ValueError("Image alignment response omitted an article")
    return aligned


def align_batch(client: OpenAI, model: str, articles: list[dict]) -> dict[str, list[dict[str, int]]]:
    payload = request_payload(articles)
    prompt = (
        "Match Palantir blog image labels to Korean summary sentences. "
        "Use only each image's source section and caption; you cannot see the image itself. "
        "Prefer a sentence about the specific topic over a broad introduction that mentions several topics. "
        "Pick at most one representative image per sentence, at most three per article. "
        "Leave images out when their label does not clearly match a sentence. "
        "Do not match by image order alone. Do not generate or alter article text. "
        "Return a JSON object with articles: [{id, placements: [{image_index, paragraph_index}]}].\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0,
        max_tokens=1800,
    )
    return validate_response(articles, json.loads(response.choices[0].message.content or "{}"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="Maximum articles; 0 processes all remaining")
    parser.add_argument("--batch-size", type=int, default=5)
    parser.add_argument("--pause-seconds", type=int, default=30)
    args = parser.parse_args()
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not configured in this process")
    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)
    if "astra" in model.casefold():
        raise ValueError("This model is disabled by the project model usage restriction")
    client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1", max_retries=0)
    records = load_index(INDEX)
    pending = [item for item in records.values() if candidate(item)]
    if args.limit > 0:
        pending = pending[:args.limit]
    print(f"Legacy articles with unlabeled media: {len(pending)}", flush=True)
    completed = 0
    for offset in range(0, len(pending), args.batch_size):
        batch = pending[offset:offset + args.batch_size]
        for attempt in range(3):
            try:
                aligned = align_batch(client, model, batch)
                break
            except RateLimitError:
                if attempt == 2:
                    raise
                time.sleep(60 * (attempt + 1))
        checked_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        for article in batch:
            article["legacy_image_placements"] = aligned[article["id"]]
            article["legacy_media_checked_at"] = checked_at
            completed += 1
        save_index(INDEX, records)
        print(f"Aligned {completed}/{len(pending)} articles", flush=True)
        if offset + args.batch_size < len(pending):
            time.sleep(args.pause_seconds)
    if completed:
        rebuild_archives(records.values(), ROOT / "archive")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
