"""Apply a reviewed source-grounded enrichment to one article, without an LLM."""

import argparse
import json
from pathlib import Path

from palantir_news.archive import archive_path, rebuild_archives
from palantir_news.cli import load_index, load_source_cache, save_index
from palantir_news.summarizer import ANALYSIS_VERSION, validate_analysis

ROOT = Path(__file__).resolve().parents[1]


def enrich(root: Path, article_id: str) -> None:
    index = root / "data/articles.jsonl"
    records = load_index(index)
    article = records[article_id]
    reviewed = json.loads((root / "data/enrichments" / f"{article_id}.json").read_text(encoding="utf-8"))
    source = load_source_cache(root, article)
    if not source:
        raise ValueError("A verified local source body is required")
    newsletter = article["analysis"]["newsletter"]
    original = newsletter["sections"]
    role, pilot, iteration = original[0], original[1], original[-1]
    sections = [role]
    for index_number, schedule in enumerate(reviewed["schedules"]):
        section = dict(pilot) if index_number == 0 else {"paragraphs": schedule["paragraphs"]}
        section.update(heading=schedule["heading"], source_heading=schedule["source_heading"])
        section["evidence"] = [{
            "kind": "timeline", "title": schedule["title"], "source_id": schedule["source_id"],
            "columns": ["시간", "업무"], "rows": schedule["rows"], "note": reviewed["note"],
        }]
        sections.append(section)
    sections.append(iteration)
    newsletter["sections"] = sections
    newsletter["insight"] = reviewed["insight"]
    # The earlier introduction inferred manual daily checks that Sabine did not claim.
    newsletter["lead"][0] = "미국 대형 약국 체인의 파일럿에서 Palantir는 고객과 업무 흐름을 함께 만들고 있었습니다. 목표는 운영을 더 잘 파악하고 일부 절차를 자동화해, 고객이 전문성이 필요한 문제에 집중하도록 돕는 것입니다."
    newsletter["highlights"] = [newsletter["lead"][0].split(". ")[1], "실제 현장에서는 두 역할의 구분이 매우 모호하다."]
    from palantir_news.summarizer import normalize_newsletter
    source["source_headings"] = list(dict.fromkeys((source.get("source_headings") or []) + [s["source_heading"] for s in reviewed["schedules"]]))
    article["source_headings"] = source["source_headings"]
    normalize_newsletter(source, newsletter)
    validate_analysis({**article, "body": source["body"]}, article["analysis"])
    article["analysis_version"] = ANALYSIS_VERSION
    save_index(index, records)
    day = archive_path(root / "archive", article["published_at"])
    rebuild_archives([row for row in records.values() if archive_path(root / "archive", row["published_at"]) == day], root / "archive")
    print(f"Enriched {article_id}: 3 schedules, 28 source time slots")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("article_id")
    args = parser.parse_args()
    enrich(ROOT, args.article_id)
