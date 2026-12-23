import copy
import json

import pytest
from bs4 import BeautifulSoup

from palantir_news.evidence import extract_structures, render_evidence, source_schedules, validate_evidence
from palantir_news.summarizer import build_prompt
from scripts.build_site import ROOT, SITE_URL, article_page


def source():
    return {"body": "Pilot\n\n09:00 AM — Check goals\n\n10:00 AM — Standup\n\n10:15 AM — Build ERP.\n\nInternal\n\n11:00 AM — Review\n\n01:30 PM — Code\n\n06:00 PM — Standup", "source_headings": ["Pilot", "Internal"]}


def newsletter():
    return {"sections": [{"evidence": [{"kind": "timeline", "title": schedule["heading"],
        "source_id": schedule["id"], "columns": ["시간", "업무"],
        "rows": [[item["time"], "한국어 업무"] for item in schedule["items"]]}]}
        for schedule in source_schedules(source())]}


def test_extract_separate_schedules_without_treating_short_tasks_as_headings():
    schedules = source_schedules(source())
    assert [s["heading"] for s in schedules] == ["Pilot", "Internal"]
    assert [len(s["items"]) for s in schedules] == [3, 3]
    assert schedules[0]["items"][-1]["detail"] == "Build ERP."
    assert source_schedules({"body": source()["body"]}) == schedules


@pytest.mark.parametrize("defect", ["missing_table", "missing_row", "reordered", "invented_time", "wrong_role", "duplicate"])
def test_missing_or_changed_source_schedule_is_rejected(defect):
    value = newsletter()
    table = value["sections"][0]["evidence"][0]
    if defect == "missing_table":
        value["sections"].pop()
    elif defect == "missing_row":
        table["rows"].pop()
    elif defect == "reordered":
        table["rows"].reverse()
    elif defect == "invented_time":
        table["rows"][0][0] = "08:00 AM"
    elif defect == "wrong_role":
        table["source_id"] = "schedule-2"
    else:
        value["sections"].append(copy.deepcopy(value["sections"][0]))
    with pytest.raises(ValueError):
        validate_evidence(source(), value)


def test_complete_schedule_and_plain_articles_pass():
    validate_evidence(source(), newsletter())
    validate_evidence({"body": "No schedule here."}, {"sections": []})


def test_table_requires_grounded_numbers_and_rectangular_rows():
    article = {"body": "Latency was 10 ms in the pilot."}
    block = {"kind": "comparison", "title": "Latency", "source_excerpt": article["body"],
             "columns": ["항목", "값"], "rows": [["지연", "10 ms"]]}
    value = {"sections": [{"evidence": [block]}]}
    validate_evidence(article, value)
    block["rows"][0][1] = "999 ms"
    with pytest.raises(ValueError, match="numbers absent"):
        validate_evidence(article, value)
    block["rows"] = [["Only one cell"]]
    with pytest.raises(ValueError, match="match columns"):
        validate_evidence(article, value)


def test_schedule_survives_middle_body_truncation_in_prompt():
    article = source()
    article["body"] = "A" * 13000 + "\n\n" + article["body"] + "\n\n" + "Z" * 6500
    prompt = build_prompt(article)
    assert "[중간 부분 생략]" in prompt
    assert '"time": "10:15 AM"' in prompt
    assert '"heading": "Internal"' in prompt
    assert '"evidence"' in prompt


def test_markdown_escapes_html_and_table_delimiters():
    block = {"title": "<script>bad</script>", "columns": ["시간", "업무"],
             "rows": [["09:00 AM", "A | B <img src=x>"]]}
    text = "\n".join(render_evidence(block))
    assert "<script>" not in text
    assert "&#124;" in text
    assert "&lt;img" in text


def test_reviewed_deployment_strategist_page_preserves_all_28_rows():
    article = next(json.loads(line) for line in (ROOT / "data/articles.jsonl").read_text(encoding="utf-8").splitlines()
                   if json.loads(line)["id"] == "951cb59a5a96")
    template = (ROOT / "site/article.html").read_text(encoding="utf-8")
    dom = BeautifulSoup(article_page(article, template, SITE_URL), "html.parser")
    tables = dom.select(".evidence-scroll table")
    assert len(tables) == 3
    assert [len(table.select("tbody tr")) for table in tables] == [8, 9, 11]
    assert all(table.caption for table in tables)
    assert all(table.find_parent("section", class_="newsletter-section") for table in tables)
    assert "전사 표준 근무표가 아닙니다" in dom.get_text()
    assert not dom.select(".newsletter-closing table")
    for table in tables:
        assert table.select_one('thead th[scope="col"]')
        assert table.select_one('tbody th[scope="row"]')


def structured_source():
    soup = BeautifulSoup('<h2>Deployment</h2><ol><li>Inspect sources</li><li>Build mapping</li><li>Review results</li></ol>'
                         '<h2>Latency comparison</h2><table><tr><th>Mode</th><th>Latency (ms)</th></tr>'
                         '<tr><td>Before</td><td>20</td></tr><tr><td>After</td><td>10</td></tr></table>', 'html.parser')
    return {"body": soup.get_text(" ", strip=True), "source_structures": extract_structures(soup)}


def structured_newsletter(article):
    return {"sections": [{"evidence": [
        {"kind": block["kind"], "title": block["heading"], "source_id": block["id"],
         "columns": block["columns"], "rows": copy.deepcopy(block["rows"])}
        for block in article["source_structures"]
    ]}]}


def test_extract_tables_and_steps_from_any_article_not_one_role_article():
    article = structured_source()
    blocks = article["source_structures"]
    assert [block["kind"] for block in blocks] == ["steps", "table"]
    assert blocks[0]["rows"] == [["1", "Inspect sources"], ["2", "Build mapping"], ["3", "Review results"]]
    assert blocks[1]["columns"] == ["Mode", "Latency (ms)"]
    validate_evidence(article, structured_newsletter(article))
    prompt = build_prompt(article)
    assert "모든 신규 글과 과거 글 재작성" in prompt
    assert '"id": "structure-2"' in prompt


@pytest.mark.parametrize("defect", ["missing", "step_order", "table_row", "number"])
def test_all_articles_reject_omitted_steps_tables_or_invented_metrics(defect):
    article = structured_source()
    newsletter = structured_newsletter(article)
    blocks = newsletter["sections"][0]["evidence"]
    if defect == "missing":
        blocks.pop()
    elif defect == "step_order":
        blocks[0]["rows"].reverse()
    elif defect == "table_row":
        blocks[1]["rows"].pop()
    else:
        blocks[1]["rows"][0][1] = "999"
    with pytest.raises(ValueError):
        validate_evidence(article, newsletter)


def test_reference_list_does_not_force_an_unnecessary_visual():
    soup = BeautifulSoup('<h2>References</h2><ol><li>A</li><li>B</li><li>C</li></ol>', 'html.parser')
    assert extract_structures(soup) == []


def test_source_evidence_is_not_saved_in_public_index(tmp_path):
    from palantir_news.cli import save_index
    article = {"id": "test", "published_at": "2022-01-01", **structured_source()}
    path = tmp_path / 'index.jsonl'
    save_index(path, {"test": article})
    saved = json.loads(path.read_text(encoding='utf-8'))
    assert 'source_structures' not in saved
    assert 'body' not in saved


def test_existing_newsletters_enter_global_rewrite_queue():
    from palantir_news.cli import select_pending
    records = {str(version): {"id": str(version), "published_at": "2021-01-01T00:00:00Z",
                              "analysis_status": "complete", "analysis_version": version,
                              "analysis": {"summary": "기존 글의 상세 설명입니다. " * 30}}
               for version in [4, 5]}
    assert {row['id'] for row in select_pending(records, 10)} == {'4', '5'}
