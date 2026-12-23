"""Write analyzed Palantir posts into year/month/day Markdown archives."""

from __future__ import annotations

import re
from html import escape
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from .evidence import render_evidence


def archive_path(root: Path, published_at: str) -> Path:
    published = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
    return root / str(published.year) / f"{published.month:02d}월" / f"{published:%Y-%m-%d}.md"


def mark_highlights(paragraph: str, highlights: list[str], bold_terms: list[str] | None = None) -> str:
    matches = []
    for sentence in highlights:
        for match in re.finditer(re.escape(sentence), paragraph):
            matches.append((match.start(), match.end(), "mark"))
    marked = [(start, end) for start, end, _ in matches]
    for term in bold_terms or []:
        for match in re.finditer(re.escape(term), paragraph):
            if not any(match.start() < end and match.end() > start for start, end in marked):
                matches.append((match.start(), match.end(), "strong"))
    matches.sort(key=lambda item: (item[0], item[2] != "mark", -item[1]))
    parts = []
    cursor = 0
    for start, end, kind in matches:
        if start < cursor:
            continue
        parts.extend((escape(paragraph[cursor:start], quote=False), f"<{kind}>{escape(paragraph[start:end], quote=False)}</{kind}>"))
        cursor = end
    parts.append(escape(paragraph[cursor:], quote=False))
    return "".join(parts)


def _media_label(value: str) -> str:
    return re.sub(r"[\[\]\r\n]", " ", value).strip()


def _append_product_media(lines: list[str], media: list[dict[str, str]]) -> None:
    if not media:
        return
    source = media[0]
    lines.extend([f"**Palantir 제품 자료:** [{_media_label(source['source_title'])}]({source['source_url']})", ""])
    for item in media:
        label = _media_label(item.get("caption") or source["source_title"])
        if item.get("kind") == "image":
            lines.extend([f"![{label}]({item['url']})", "", f"*{label}*", ""])
        elif item.get("kind") == "video":
            lines.extend([f"[제품 영상: {label}]({item['url']})", ""])


_MEDIA_STOPWORDS = {
    "about", "and", "building", "data", "for", "foundry", "from",
    "how", "image", "palantir", "technology", "the", "this", "using",
    "what", "with", "your",
}


def _media_tokens(value: str) -> set[str]:
    return {
        token for token in re.findall(r"[a-z][a-z0-9-]{3,}", value.casefold())
        if token not in _MEDIA_STOPWORDS
    }


def _image_placements(newsletter: dict[str, Any], images: list[dict[str, str]]) -> dict[tuple[int, int], dict[str, str]]:
    """Place only images with a source-heading or specific term match."""
    sections = newsletter.get("sections") or []
    candidates: list[list[dict[str, str]]] = [[] for _ in sections]
    for image in images:
        label = str(image.get("section") or "")
        tokens = _media_tokens(" ".join((label, str(image.get("caption") or ""))))
        scores = []
        for section in sections:
            source_heading = str(section.get("source_heading") or "")
            text = " ".join((str(section.get("heading") or ""), *(section.get("paragraphs") or [])))
            exact = bool(label and source_heading and label.casefold() == source_heading.casefold())
            scores.append(100 if exact else len(tokens & _media_tokens(text)))
        if scores and max(scores) > 0:
            candidates[scores.index(max(scores))].append(image)

    placements = {}
    for section_index, section in enumerate(sections):
        paragraphs = section.get("paragraphs") or []
        available = set(range(len(paragraphs)))
        for image in candidates[section_index]:
            if not available:
                break
            tokens = _media_tokens(str(image.get("caption") or ""))
            paragraph_index = max(
                sorted(available),
                key=lambda index: len(tokens & _media_tokens(str(paragraphs[index]))),
            )
            placements[section_index, paragraph_index] = image
            available.remove(paragraph_index)
    return placements


def _summary_paragraphs(summary: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+", summary.strip()) if part.strip()]


def _legacy_image_placements(
    article: dict[str, Any], paragraphs: list[str], images: list[dict[str, str]],
) -> dict[int, dict[str, str]]:
    """Use reviewed sentence-to-image indices; never infer a match from order alone."""
    placed = {}
    used_urls = {str(article.get("image_url") or "")}
    for match in article.get("legacy_image_placements") or []:
        image_index = match.get("image_index")
        paragraph_index = match.get("paragraph_index")
        if not isinstance(image_index, int) or not isinstance(paragraph_index, int):
            continue
        if not 0 <= image_index < len(images) or not 0 <= paragraph_index < len(paragraphs):
            continue
        image = images[image_index]
        url = str(image.get("url") or "")
        if not url or url in used_urls or paragraph_index in placed:
            continue
        placed[paragraph_index] = image
        used_urls.add(url)
    return placed


def render_article(article: dict[str, Any], collected_on: str) -> str:
    analysis = article["analysis"]
    newsletter = analysis.get("newsletter")
    lines = [
        f"## {newsletter.get('title', analysis['title_ko']) if newsletter else '[Palantir] ' + analysis['title_ko']}",
        "",
        f"**분야:** {analysis['category']} | **중요도:** {analysis['importance']}점",
        "",
        f"**Palantir 발행일:** {article['published_at']}",
        "",
        f"**수집일:** {collected_on}",
        "",
    ]
    images = article.get("inline_images") or []
    product_media = article.get("related_media") or []
    if newsletter:
        highlights = newsletter.get("highlights") or []
        bold_terms = newsletter.get("bold_terms") or []
        lines.extend([f"*{newsletter['dek']}*", ""])
        for paragraph in newsletter["lead"]:
            lines.extend([mark_highlights(paragraph, highlights, bold_terms), ""])
        if article.get("image_url"):
            lines.extend([f"![Palantir 대표 이미지]({article['image_url']})", ""])
        placements = _image_placements(newsletter, images)
        for section_index, section in enumerate(newsletter["sections"]):
            lines.extend([f"### {section['heading']}", ""])
            matched_product = [item for item in product_media if item.get("section") == section["heading"]]
            product_index = 0
            for paragraph_index, paragraph in enumerate(section["paragraphs"]):
                lines.extend([mark_highlights(paragraph, highlights, bold_terms), ""])
                image = placements.get((section_index, paragraph_index))
                if image:
                    lines.extend([f"![{_media_label(image.get('caption') or section['heading'])}]({image['url']})", ""])
                    if image.get("caption"):
                        lines.extend([image["caption"], ""])
                elif product_index < len(matched_product):
                    _append_product_media(lines, [matched_product[product_index]])
                    product_index += 1
            for block in section.get("evidence") or []:
                lines.extend(render_evidence(block))
        closing = newsletter["closing"]
        if isinstance(closing, list):
            closing = " ".join(part for part in closing if isinstance(part, str))
        insight = newsletter.get("insight") or closing
        lines.extend([f"### {mark_highlights(insight, highlights, bold_terms)}", ""])
    else:
        if article.get("image_url"):
            lines.extend([f"![Palantir 대표 이미지]({article['image_url']})", ""])
        lines.extend(["**요약:**", ""])
        paragraphs = _summary_paragraphs(str(analysis["summary"]))
        placements = _legacy_image_placements(article, paragraphs, images)
        for index, paragraph in enumerate(paragraphs):
            lines.extend([paragraph, ""])
            image = placements.get(index)
            if image:
                label = _media_label(image.get("caption") or image.get("section") or analysis["title_ko"])
                lines.extend([f"![{label}]({image['url']})", ""])
                if image.get("caption"):
                    lines.extend([f"*{_media_label(image['caption'])}*", ""])
        if analysis.get("key_points"):
            lines.extend(["**핵심 내용:**", ""])
            lines.extend(f"- {point}" for point in analysis["key_points"])
            lines.append("")
        if analysis.get("technical_detail"):
            lines.extend(["**기술 해설:**  ", str(analysis["technical_detail"]), ""])
        lines.extend(["**쉬운설명:**", "", str(analysis["easy_explainer"]), ""])
    lines.extend([
        f"**출처:** {article['url']}",
        "",
    ])
    if not newsletter:
        lines.extend([f"**Palantir 제목:** {article['title']}", ""])
    return "\n".join(lines)


def rebuild_archives(articles: Iterable[dict[str, Any]], root: Path) -> int:
    """Rebuild deterministic archives for every successfully analyzed article."""
    grouped: dict[Path, list[dict[str, Any]]] = defaultdict(list)
    for article in articles:
        if article.get("analysis_status") != "complete" or not article.get("analysis"):
            continue
        grouped[archive_path(root, article["published_at"])].append(article)

    collected_on = date.today().isoformat()
    for path, items in grouped.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        previous_dates = {}
        if path.exists():
            old_content = path.read_text(encoding="utf-8")
            previous_dates = {
                match.group("url"): match.group("date")
                for match in re.finditer(
                    r"\*\*수집일:\*\* (?P<date>\d{4}-\d{2}-\d{2}).*?\*\*출처:\*\* (?P<url>https?://\S+)",
                    old_content,
                    re.DOTALL,
                )
            }
        day = path.stem
        content = [
            f"# Palantir News ({day})",
            "",
            "*Official Palantir Blog articles, summarized in Korean*",
            "",
            "---",
            "",
        ]
        for article in sorted(items, key=lambda item: item["published_at"]):
            content.append(render_article(article, previous_dates.get(article["url"], collected_on)))
        path.write_text("\n".join(content).rstrip() + "\n", encoding="utf-8")
    return sum(len(items) for items in grouped.values())

