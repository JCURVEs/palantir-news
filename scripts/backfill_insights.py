"""Write a distinct, source-grounded one-sentence insight for existing newsletters."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from pathlib import Path

from openai import OpenAI, RateLimitError

from palantir_news.archive import rebuild_archives
from palantir_news.cli import load_index, save_index
from palantir_news.summarizer import DEFAULT_MODEL


ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "data" / "articles.jsonl"


def candidate(article: dict) -> bool:
    newsletter = (article.get("analysis") or {}).get("newsletter") or {}
    return article.get("analysis_status") == "complete" and bool(newsletter) and not newsletter.get("insight")


def payload(articles: list[dict]) -> list[dict]:
    return [
        {
            "id": article["id"],
            "title": article["analysis"]["title_ko"],
            "summary": article["analysis"]["summary"],
            "closing": article["analysis"]["newsletter"]["closing"],
        }
        for article in articles
    ]


def validate(articles: list[dict], result: dict) -> dict[str, str]:
    expected = {article["id"]: article for article in payload(articles)}
    items = result.get("articles")
    if not isinstance(items, list) or len(items) != len(expected):
        raise ValueError("Missing insight articles")
    insights = {}
    for item in items:
        if not isinstance(item, dict) or item.get("id") not in expected or item["id"] in insights:
            raise ValueError("Unknown or duplicate insight article")
        insight = item.get("insight")
        if not isinstance(insight, str):
            raise ValueError("Insight must be a sentence")
        insight = insight.strip()
        if not 30 <= len(insight) <= 130 or "\n" in insight or not insight.endswith((".", "?", "!")):
            raise ValueError("Insight must be one concise line")
        if len(re.split(r"(?<=[.!?])\s+", insight)) != 1 or any(term in insight for term in ("원문", "이 글은", "이 기사는")):
            raise ValueError("Insight is not a reader-facing sentence")
        source = expected[item["id"]]
        source_text = " ".join((source["title"], source["summary"], source["closing"]))
        for number in re.findall(r"\d[\d,.]*", insight):
            if number not in source_text:
                raise ValueError("Insight introduces an unsupported number")
        insights[item["id"]] = insight
    if len(set(insights.values())) != len(insights):
        raise ValueError("Insights must differ by article")
    return insights


def generate(client: OpenAI, model: str, articles: list[dict]) -> dict[str, str]:
    prompt = (
        "For each Korean Palantir newsletter, write ONE distinct Korean insight sentence. "
        "Use only the supplied title, summary and closing as factual evidence. "
        "Explain the specific mechanism or practical implication; do not merely repeat the title, "
        "use a generic lesson, or say 'this article'. No invented facts, outcomes, numbers or quotes. "
        "Each insight must be 30-130 Korean characters, one sentence ending in a period. "
        "Return JSON only: {articles:[{id,insight}]}.\n"
        + json.dumps(payload(articles), ensure_ascii=False)
    )
    response = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0.2,
        max_tokens=1800,
    )
    return validate(articles, json.loads(response.choices[0].message.content or "{}"))


def generate_resilient(client: OpenAI, model: str, articles: list[dict]) -> dict[str, str]:
    try:
        return generate(client, model, articles)
    except ValueError:
        if len(articles) == 1:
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
    parser.add_argument("--pause-seconds", type=int, default=30)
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
    print(f"Newsletters needing insights: {len(pending)}", flush=True)
    completed = 0
    try:
        for offset in range(0, len(pending), args.batch_size):
            batch = pending[offset:offset + args.batch_size]
            for attempt in range(3):
                try:
                    insights = generate_resilient(client, model, batch)
                    break
                except RateLimitError:
                    if attempt == 2:
                        raise
                    time.sleep(60 * (attempt + 1))
            for article in batch:
                article["analysis"]["newsletter"]["insight"] = insights[article["id"]]
                completed += 1
            save_index(INDEX, records)
            print(f"Added {completed}/{len(pending)} insights", flush=True)
            if offset + args.batch_size < len(pending):
                time.sleep(args.pause_seconds)
    finally:
        if completed:
            rebuild_archives(records.values(), ROOT / "archive")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
