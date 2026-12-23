"""Preserve structured source evidence independently of prose compression."""

import re
from typing import Any


TIME = re.compile(r"\b(?:0?[1-9]|1[0-2]):[0-5]\d\s*[AP]M\b", re.I)


def extract_structures(soup) -> list[dict[str, Any]]:
    """Keep small factual tables and ordered procedures before HTML is flattened."""
    structures = []
    heading = ""
    for node in soup.find_all(["h2", "h3", "h4", "table", "ol"]):
        if node.name.startswith("h"):
            heading = node.get_text(" ", strip=True)
            continue
        if re.search(r"references|footnotes|bibliography", heading, re.I):
            continue
        if node.name == "table":
            if node.find(attrs={"rowspan": True}) or node.find(attrs={"colspan": True}):
                continue
            values = [[cell.get_text(" ", strip=True) for cell in row.find_all(["th", "td"], recursive=False)]
                      for row in node.find_all("tr")]
            if not values or not 2 <= len(values[0]) <= 4 or not 2 <= len(values) <= 41:
                continue
            if any(len(row) != len(values[0]) or not all(row) for row in values):
                continue
            columns, rows = values[0], values[1:]
            kind = "table"
        else:
            if node.find_parent("ol"):
                continue
            items = [item.get_text(" ", strip=True) for item in node.find_all("li", recursive=False)]
            if not 3 <= len(items) <= 20 or not all(items):
                continue
            columns = ["Step", "Action"]
            rows = [[str(index + 1), text] for index, text in enumerate(items)]
            kind = "steps"
        structures.append({
            "id": f"structure-{len(structures) + 1}", "kind": kind, "heading": heading,
            "columns": columns, "rows": rows, "source_text": node.get_text(" ", strip=True),
        })
    return structures


def source_schedules(article: dict[str, Any]) -> list[dict[str, Any]]:
    body = str(article.get("body") or "")
    headings = list(article.get("source_headings") or [])
    # Older caches kept subheadings as plain standalone paragraphs.
    headings.extend(text for text in re.findall(
        r"(?:^|\n\n)([^\n]{4,120})\n\n(?=(?:0?[1-9]|1[0-2]):[0-5]\d\s*[AP]M\b)", body, re.I,
    ) if not TIME.search(text))
    headings = list(dict.fromkeys(headings))
    positions = sorted(
        (match.start(), heading)
        for heading in headings if isinstance(heading, str) and heading
        for match in re.finditer(re.escape(heading), body)
    )
    groups = {}
    matches = list(TIME.finditer(body))
    for index, match in enumerate(matches):
        heading = next((text for position, text in reversed(positions) if position < match.start()), "Schedule")
        end = matches[index + 1].start() if index + 1 < len(matches) else len(body)
        end = min(end, next((position for position, _ in positions if position > match.start()), end))
        groups.setdefault(heading, []).append({
            "time": match.group(),
            "detail": body[match.end():end].strip(" \n\t—–-:>")[:500],
        })
    return [
        {"id": f"schedule-{index + 1}", "heading": heading, "items": items}
        for index, (heading, items) in enumerate(
            (pair for pair in groups.items() if len(pair[1]) >= 3)
        )
    ]


def validate_evidence(article: dict[str, Any], newsletter: dict[str, Any]) -> None:
    schedules = {item["id"]: item for item in source_schedules(article)}
    structures = {item["id"]: item for item in article.get("source_structures") or []}
    covered = {}
    for section in newsletter.get("sections") or []:
        blocks = section.get("evidence") or []
        if not isinstance(blocks, list):
            raise ValueError("Evidence must be a list")
        for block in blocks:
            if not isinstance(block, dict) or block.get("kind") not in {"table", "timeline", "comparison", "steps"}:
                raise ValueError("Unknown evidence kind")
            columns, rows = block.get("columns"), block.get("rows")
            if not isinstance(columns, list) or not 2 <= len(columns) <= 4 or any(not isinstance(x, str) or not x.strip() for x in columns):
                raise ValueError("Evidence needs 2-4 named columns")
            if not isinstance(rows, list) or not 1 <= len(rows) <= 40 or any(
                not isinstance(row, list) or len(row) != len(columns)
                or any(not isinstance(cell, str) or not cell.strip() or len(cell) > 500 for cell in row)
                for row in rows
            ):
                raise ValueError("Evidence rows must match columns")
            if not isinstance(block.get("title"), str) or not block["title"].strip():
                raise ValueError("Evidence needs a specific title")
            if block.get("kind") == "timeline":
                source_id = block.get("source_id")
                if source_id not in schedules or source_id in covered:
                    raise ValueError("Timeline references unknown or repeated source schedule")
                expected = [re.sub(r"\s", "", item["time"]).upper() for item in schedules[source_id]["items"]]
                actual = [re.sub(r"\s", "", row[0]).upper() for row in rows]
                if actual != expected:
                    raise ValueError("Timeline must preserve every source time in order")
                covered[source_id] = True
            elif block.get("source_id") in structures:
                source_id = block["source_id"]
                structure = structures[source_id]
                if source_id in covered or len(rows) != len(structure["rows"]):
                    raise ValueError("Structured evidence must preserve every source row")
                if structure["kind"] == "steps":
                    if block["kind"] != "steps" or [row[0] for row in rows] != [row[0] for row in structure["rows"]]:
                        raise ValueError("Procedure steps must preserve source order")
                elif block["kind"] not in {"table", "comparison"}:
                    raise ValueError("Source table needs a table or comparison")
                numbers = lambda text: {token.replace(",", "") for token in re.findall(r"\d+(?:[.,]\d+)*", text)}
                cells = (cell for row in rows for cell in (row[1:] if structure["kind"] == "steps" else row))
                if not numbers(" ".join(cells)).issubset(numbers(structure["source_text"])):
                    raise ValueError("Structured evidence introduces unsupported numbers")
                covered[source_id] = True
            else:
                if block.get("source_id") or block["kind"] == "steps":
                    raise ValueError("Evidence references an unknown source structure")
                excerpt = block.get("source_excerpt")
                if not isinstance(excerpt, str) or len(excerpt.strip()) < 10 or excerpt not in str(article.get("body") or ""):
                    raise ValueError("Table needs an exact supporting source excerpt")
                numbers = lambda text: {token.replace(",", "") for token in re.findall(r"\d+(?:[.,]\d+)*", text)}
                if not numbers(" ".join(cell for row in rows for cell in row)).issubset(numbers(excerpt)):
                    raise ValueError("Table contains numbers absent from its supporting excerpt")
    if set(covered) != set(schedules) | set(structures):
        raise ValueError("Newsletter omits a source schedule or structure; add its evidence block")


def render_evidence(block: dict[str, Any]) -> list[str]:
    from html import escape

    def cell(value):
        return escape(str(value), quote=False).replace("|", "&#124;").replace("\n", "<br>")

    columns = block["columns"]
    lines = [f"**{cell(block['title'])}**", "", "| " + " | ".join(map(cell, columns)) + " |",
             "| " + " | ".join("---" for _ in columns) + " |"]
    lines.extend("| " + " | ".join(map(cell, row)) + " |" for row in block["rows"])
    lines.append("")
    if block.get("note"):
        lines.extend([f"*{cell(block['note'])}*", ""])
    return lines
