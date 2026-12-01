"""Condense existing newsletter insights into article-specific closing headings."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path

from openai import BadRequestError, OpenAI, RateLimitError

from palantir_news.archive import rebuild_archives
from palantir_news.cli import load_index, save_index
from palantir_news.summarizer import DEFAULT_MODEL
from scripts.backfill_insights import payload, validate


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "data" / "articles.jsonl"


def candidate(article: dict) -> bool:
    newsletter = (article.get("analysis") or {}).get("newsletter") or {}
    return article.get("analysis_status") == "complete" and len(newsletter.get("insight") or "") > 60


def generate(client: OpenAI, model: str, articles: list[dict]) -> dict[str, str]:
    items = payload(articles)
    for item, article in zip(items, articles):
        item["current_insight"] = article["analysis"]["newsletter"]["insight"]
    prompt = (
        "Rewrite each current_insight as a DISTINCT, concrete Korean closing subheading. "
        "It must be ONE full sentence of 25-60 characters ending in a period. "
        "Aim for 45-50 characters so the final sentence never exceeds 60. Count its characters before returning. "
        "Keep the specific mechanism or implication, not a generic lesson or the article title. "
        "Use only the supplied title, summary, closing, and current_insight. "
        "Do not invent facts, numbers, outcomes, or quotes. "
        "Return JSON only: {articles:[{id,insight}]}.\n"
        + json.dumps(items, ensure_ascii=False)
    )
    options = {}
    if model.startswith("openai/gpt-oss-"):
        options = {
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "closing_headings",
                    "strict": True,
                    "schema": {
                        "type": "object",
                        "properties": {
                            "articles": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {"id": {"type": "string"}, "insight": {"type": "string"}},
                                    "required": ["id", "insight"],
                                    "additionalProperties": False,
                                },
                            }
                        },
                        "required": ["articles"],
                        "additionalProperties": False,
                    },
                },
            },
            "extra_body": {"reasoning_effort": "low", "reasoning_format": "hidden"},
        }
    else:
        options = {"response_format": {"type": "json_object"}}
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4 if len(articles) == 1 else 0.2,
        max_tokens=2000 if model.startswith("openai/gpt-oss-") else 1200,
        **options,
    )
    return validate(articles, json.loads(response.choices[0].message.content or "{}"))


def _retryable_format_error(error: Exception) -> bool:
    return isinstance(error, ValueError) or (
        isinstance(error, BadRequestError) and error.code == "json_validate_failed"
    )


def _rate_limit_delay(error: RateLimitError) -> float:
    match = re.search(r"Please try again in (?:(\d+)m)?([\d.]+)s", str(error))
    if match:
        return int(match.group(1) or 0) * 60 + float(match.group(2)) + 2
    return 30


def _generate_with_rate_limit(client: OpenAI, model: str, articles: list[dict]) -> dict[str, str]:
    for attempt in range(8):
        try:
            return generate(client, model, articles)
        except RateLimitError as error:
            if attempt == 7:
                raise
            time.sleep(_rate_limit_delay(error))
    raise RuntimeError("Unreachable rate limit retry")


def generate_resilient(client: OpenAI, model: str, articles: list[dict]) -> dict[str, str | None]:
    if len(articles) == 1:
        for attempt in range(3):
            try:
                return _generate_with_rate_limit(client, model, articles)
            except (ValueError, BadRequestError) as error:
                if not _retryable_format_error(error):
                    raise
                if attempt == 2:
                    print(f"Needs manual heading review: {articles[0]['id']}", flush=True)
                    return {articles[0]["id"]: None}
    try:
        return _generate_with_rate_limit(client, model, articles)
    except (ValueError, BadRequestError) as error:
        if not _retryable_format_error(error):
            raise
        middle = len(articles) // 2
        return {
            **generate_resilient(client, model, articles[:middle]),
            **generate_resilient(client, model, articles[middle:]),
        }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=5)
    parser.add_argument("--pause-seconds", type=int, default=10)
    args = parser.parse_args()
    if args.batch_size < 1 or args.pause_seconds < 0:
        parser.error("Batch size must be positive and pause must not be negative")
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("GROQ_API_KEY is not configured in this process")
    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)
    if "astra" in model.casefold():
        raise ValueError("This model is disabled by the project model usage restriction")
    client = OpenAI(api_key=key, base_url="https://api.groq.com/openai/v1", max_retries=0)
    records = load_index(INDEX)
    pending = [article for article in records.values() if candidate(article)]
    if args.limit > 0:
        pending = pending[:args.limit]
    print(f"Long closing insights: {len(pending)}", flush=True)
    completed = 0
    try:
        for offset in range(0, len(pending), args.batch_size):
            batch = pending[offset:offset + args.batch_size]
            insights = generate_resilient(client, model, batch)
            for article in batch:
                insight = insights[article["id"]]
                if insight:
                    article["analysis"]["newsletter"]["insight"] = insight
                    completed += 1
            save_index(INDEX, records)
            print(f"Shortened {completed}/{len(pending)} insights", flush=True)
            if offset + args.batch_size < len(pending):
                time.sleep(args.pause_seconds)
    finally:
        if completed:
            rebuild_archives(records.values(), ROOT / "archive")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
