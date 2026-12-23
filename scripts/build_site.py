"""Build a self-contained GitHub Pages edition from the curated article index."""

from __future__ import annotations

import argparse
import json
import re
import shutil
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import markdown
from bs4 import BeautifulSoup

from palantir_news.archive import render_article

ROOT = Path(__file__).resolve().parents[1]
SITE_URL = "https://jcurves.github.io/palantir-news"


def eligible(article: dict) -> bool:
    return bool(re.fullmatch(r"[a-f0-9]{12}", article.get("id", ""))
                and article.get("analysis_status") == "complete"
                and (article.get("analysis") or {}).get("summary"))


def safe_content(text: str) -> BeautifulSoup:
    soup = BeautifulSoup(markdown.markdown(text, extensions=["tables", "fenced_code"]), "html.parser")
    allowed = {"p", "h2", "h3", "h4", "ul", "ol", "li", "strong", "em", "mark",
               "a", "img", "blockquote", "code", "pre", "br", "hr", "table", "thead",
               "tbody", "tr", "th", "td"}
    for tag in list(soup.find_all(True)):
        if tag.name not in allowed:
            tag.decompose()
            continue
        tag.attrs = {k: v for k, v in tag.attrs.items() if k in {"href", "src", "alt", "title"}}
        for key in ("href", "src"):
            if key in tag.attrs:
                value = str(tag[key])
                if urlsplit(value).scheme != "https" and not value.startswith(("./", "#")):
                    del tag[key]
        if tag.name == "img":
            tag["loading"] = "lazy"
            tag["decoding"] = "async"
            tag["class"] = "summary-image"
        if tag.name == "mark":
            tag["class"] = "newsletter-mark"
        if tag.name == "strong":
            tag["class"] = "newsletter-bold"
    return soup


def article_page(article: dict, template: str, site_url: str) -> str:
    analysis = article["analysis"]
    newsletter = analysis.get("newsletter") or {}
    title = newsletter.get("title") or analysis.get("title_ko") or article["title"]
    description = str(newsletter.get("dek") or analysis["summary"])[:180]
    # Reuse the archive's reviewed paragraph-to-image mapping and rich emphasis.
    rendered = render_article(article, str(article["published_at"])[:10])
    body = rendered.split("\n\n", 4)[-1]
    body = body.split("**출처:**", 1)[0]
    content = safe_content(body)
    for table in content.find_all("table"):
        table["class"] = "evidence-table"
        region = content.new_tag("div", attrs={"class": "evidence-scroll", "tabindex": "0", "role": "region"})
        preceding = table.find_previous_sibling("p")
        label = preceding.get_text(" ", strip=True) if preceding else "주요 근거 표"
        region["aria-label"] = label
        caption = content.new_tag("caption")
        caption.string = label
        table.insert(0, caption)
        if preceding and preceding.find("strong") and preceding.get_text(" ", strip=True) == label:
            preceding.decompose()
        for heading in table.select("thead th"):
            heading["scope"] = "col"
        for row in table.select("tbody tr"):
            heading = row.find("td")
            if heading:
                heading.name = "th"
                heading["scope"] = "row"
        table.wrap(region)
    for link in content.find_all("a", href=True):
        url = urlsplit(link["href"])
        if url.scheme == "https" and url.hostname == "videos.ctfassets.net" and url.path.startswith("/xrfr7uokpv1b/"):
            video = content.new_tag("video", src=link["href"], controls="", preload="metadata", playsinline="", attrs={"class": "product-video"})
            link.replace_with(video)
    wrapper = BeautifulSoup("", "html.parser")
    current = wrapper.new_tag("div", attrs={"class": "newsletter-lead"})
    wrapper.append(current)
    headings = list(content.find_all("h3"))
    last_heading = headings[-1] if headings else None
    for child in list(content.contents):
        if getattr(child, "name", None) == "h3":
            closing = child is last_heading and bool(newsletter)
            current = wrapper.new_tag("section", attrs={"class": "newsletter-closing" if closing else "newsletter-section"})
            wrapper.append(current)
            child.name = "h2"
        current.append(child.extract())
    dom = BeautifulSoup(template, "html.parser")
    for script in dom.find_all("script"):
        script.decompose()
    dom.head.insert(0, dom.new_tag("base", href="../../"))
    dom.title.string = f"{title} | Palantir News"
    dom.find("meta", attrs={"name": "description"})["content"] = description
    canonical = f"{site_url}/articles/{article['id']}/"
    dom.head.append(dom.new_tag("link", rel="canonical", href=canonical))
    for prop, value in {"og:title": title, "og:description": description,
                        "og:type": "article", "og:url": canonical,
                        "og:image": article.get("image_url") or f"{site_url}/assets/cover.png"}.items():
        dom.head.append(dom.new_tag("meta", attrs={"property": prop, "content": value}))
    target = dom.find(id="summary-article")
    target.clear()
    target["class"] = "summary-content newsletter-content"
    meta = dom.new_tag("p", attrs={"class": "summary-meta"})
    meta.string = f"PALANTIR NEWS LETTER · {str(article['published_at'])[:10]}"
    target.append(meta)
    h1 = dom.new_tag("h1", attrs={"class": "summary-title"})
    h1.string = title
    target.append(h1)
    target.append(wrapper)
    source = dom.new_tag("div", attrs={"class": "summary-source"})
    link = dom.new_tag("a", href=article["url"], rel="noopener noreferrer")
    link.string = "Palantir 공식 글 보기"
    source.append(link)
    note = dom.new_tag("p")
    note.string = "Palantir의 공개 자료를 바탕으로 재구성한 독립 한국어 해설입니다."
    source.append(note)
    target.append(source)
    return str(dom)


def build(output: Path, site_url: str = SITE_URL, root: Path = ROOT) -> dict:
    output = output.resolve()
    if output == root.resolve() or root.resolve().is_relative_to(output):
        raise ValueError("Output must not overwrite the repository")
    output.mkdir(parents=True, exist_ok=True)
    shutil.copytree(root / "site", output, dirs_exist_ok=True)
    rows = [json.loads(line) for line in (root / "data/articles.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    for name in ("articles.jsonl", "reading_courses.json"):
        shutil.copy2(root / "data" / name, output / name)
    shutil.copytree(root / "data/whitepapers", output / "whitepapers", dirs_exist_ok=True)
    template = (root / "site/article.html").read_text(encoding="utf-8")
    published = [row for row in rows if eligible(row)]
    # Each generated directory owns its HTML; pending articles never get a page.
    for row in published:
        path = output / "articles" / row["id"] / "index.html"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(article_page(row, template, site_url), encoding="utf-8")
    index = BeautifulSoup((output / "index.html").read_text(encoding="utf-8"), "html.parser")
    index.head.append(index.new_tag("link", rel="canonical", href=f"{site_url}/"))
    noscript = index.new_tag("noscript")
    nav = index.new_tag("nav", attrs={"aria-label": "한국어 기사 목록"})
    for row in sorted(published, key=lambda row: row["published_at"], reverse=True):
        link = index.new_tag("a", href=f"./articles/{row['id']}/")
        link.string = (row["analysis"].get("newsletter") or {}).get("title") or row["analysis"]["title_ko"]
        p = index.new_tag("p")
        p.append(link)
        nav.append(p)
    noscript.append(nav)
    index.find("main").append(noscript)
    (output / "index.html").write_text(str(index), encoding="utf-8")
    sitemap = ET.Element("urlset", xmlns="http://www.sitemaps.org/schemas/sitemap/0.9")
    for url in [f"{site_url}/", *(f"{site_url}/articles/{row['id']}/" for row in published)]:
        ET.SubElement(ET.SubElement(sitemap, "url"), "loc").text = url
    ET.ElementTree(sitemap).write(output / "sitemap.xml", encoding="utf-8", xml_declaration=True)
    (output / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {site_url}/sitemap.xml\n", encoding="utf-8")
    (output / ".nojekyll").touch()
    report = {"articles": len(published), "newsletters": sum(bool(row['analysis'].get('newsletter')) for row in published), "url": site_url}
    (output / "build-info.json").write_text(json.dumps(report), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "_site")
    parser.add_argument("--site-url", default=SITE_URL)
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.site_url.rstrip("/"))))
