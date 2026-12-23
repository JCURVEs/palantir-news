"""Collect official Palantir Blog posts from Medium's sitemap and article metadata."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Iterable
from urllib.parse import quote, urlsplit, urlunsplit
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from .evidence import extract_structures


SITEMAP_URL = "https://blog.palantir.com/sitemap/sitemap.xml"
FEED_URL = "https://blog.palantir.com/feed"
ARTICLE_ID_RE = re.compile(r"-([0-9a-f]{8,})$")
USER_AGENT = "Palantir-News-Archive/1.0 (+https://github.com/JCURVEs/palantir-news)"
BLOCKED_PAGE_MARKERS = (
    "just a moment",
    "verify you are human",
    "checking your browser",
    "captcha challenge",
    "access denied",
    "enable javascript and cookies",
)


def normalize_url(url: str) -> str:
    """Remove tracking query strings and fragments from a canonical article URL."""
    parts = urlsplit(url.strip())
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


def official_product_link(url: str, label: str, section: str = "") -> dict[str, str] | None:
    parts = urlsplit(url.strip())
    if parts.scheme != "https" or parts.netloc not in {"www.palantir.com", "palantir.com"}:
        return None
    if not parts.path.strip("/") or "." in parts.path.rsplit("/", 1)[-1]:
        return None
    label = _clean_text(label)
    if len(label) < 4 or label.lower() in {"here", "learn more", "read more", "palantir"}:
        return None
    return {"url": urlunsplit(("https", "www.palantir.com", parts.path.rstrip("/") + "/", "", "")), "label": label, "section": section}


def official_links_from_html(soup: BeautifulSoup) -> list[dict[str, str]]:
    section = ""
    links = []
    seen = set()
    for node in soup.find_all(["h2", "h3", "a"]):
        if node.name in {"h2", "h3"}:
            section = _clean_text(node.get_text(" ", strip=True))
            continue
        link = official_product_link(str(node.get("href") or ""), node.get_text(" ", strip=True), section)
        if link and link["url"] not in seen:
            links.append(link)
            seen.add(link["url"])
    return links


def article_id_from_url(url: str) -> str | None:
    """Return a Medium article identifier when the URL is an article."""
    match = ARTICLE_ID_RE.search(normalize_url(url))
    return match.group(1) if match else None


def build_session() -> requests.Session:
    """Build a retrying HTTP session suitable for a moderate historical crawl."""
    session = requests.Session()
    retry = Retry(
        total=4,
        backoff_factor=0.8,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers.update({"User-Agent": USER_AGENT})
    return session


def parse_sitemap(xml_content: bytes | str) -> list[str]:
    """Extract canonical article URLs from a Medium publication sitemap."""
    root = ElementTree.fromstring(xml_content)
    urls: list[str] = []
    seen: set[str] = set()
    for node in root.findall(".//{*}loc"):
        url = normalize_url(node.text or "")
        if article_id_from_url(url) and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def fetch_sitemap(session: requests.Session | None = None) -> list[str]:
    """Fetch the official Palantir Blog sitemap."""
    client = session or build_session()
    response = client.get(SITEMAP_URL, timeout=30)
    response.raise_for_status()
    return parse_sitemap(response.content)


def parse_publication_feed(xml_content: bytes | str) -> list[dict[str, Any]]:
    """Create article records from the official RSS when Medium blocks article pages."""
    root = ElementTree.fromstring(xml_content)
    content_tag = "{http://purl.org/rss/1.0/modules/content/}encoded"
    articles = []
    seen = set()
    for item in root.findall("./channel/item"):
        url = normalize_url(item.findtext("link") or "")
        article_id = article_id_from_url(url)
        if urlsplit(url).netloc != "blog.palantir.com" or not article_id or article_id in seen:
            continue
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "").astimezone(timezone.utc)
        except (TypeError, ValueError):
            continue
        soup = BeautifulSoup(item.findtext(content_tag) or "", "html.parser")
        for image in soup.find_all("img"):
            source = str(image.get("src") or "")
            parts = urlsplit(source)
            if parts.scheme == "https" and parts.netloc.startswith("cdn-images-") and parts.netloc.endswith(".medium.com"):
                image["src"] = _medium_image_url(parts.path.rsplit("/", 1)[-1])
        body = _clean_text(soup.get_text(" ", strip=True))
        if not has_readable_body(body):
            continue
        cover = next((str(image.get("src")) for image in soup.find_all("img")
                      if urlsplit(str(image.get("src") or "")).netloc == "miro.medium.com"), "")
        title = _clean_text(item.findtext("title") or "")
        if not title:
            continue
        articles.append({
            "id": article_id, "url": url, "title": title, "description": body[:300],
            "published_at": published.isoformat().replace("+00:00", "Z"),
            "modified_at": "", "author": _clean_text(item.findtext("{http://purl.org/dc/elements/1.1/}creator") or "Palantir"),
            "image_url": cover, "inline_images": _html_inline_images(soup, cover),
            "related_links": official_links_from_html(soup),
            "source_headings": [_clean_text(node.get_text(" ", strip=True)) for node in soup.find_all(["h2", "h3", "h4"])],
            "body": body, "analysis": None, "analysis_status": "pending",
            "source_structures": extract_structures(soup),
        })
        seen.add(article_id)
    return articles


def fetch_publication_feed(session: requests.Session | None = None) -> list[dict[str, Any]]:
    client = session or build_session()
    response = client.get(FEED_URL, timeout=30)
    response.raise_for_status()
    return parse_publication_feed(response.content)


def _json_ld_objects(soup: BeautifulSoup) -> Iterable[dict[str, Any]]:
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        raw = script.string or script.get_text()
        if not raw.strip():
            continue
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            continue
        values = value if isinstance(value, list) else [value]
        for item in values:
            if isinstance(item, dict):
                yield item


def _clean_text(value: str) -> str:
    return " ".join(value.replace("\ufffd", "'").split())


def has_readable_body(body: str) -> bool:
    """Reject short or access-control pages before sending text to the model."""
    text = body.strip()
    prefix = text[:600].lower()
    return len(text) >= 200 and not any(marker in prefix for marker in BLOCKED_PAGE_MARKERS)


def _medium_image_url(image_id: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9*_.-]+", image_id):
        return ""
    return f"https://miro.medium.com/v2/resize:fit:1200/{image_id}"


def _html_inline_images(article: Any, cover_url: str) -> list[dict[str, str]]:
    images: list[dict[str, str]] = []
    seen = {cover_url}
    section = ""
    for node in article.find_all(["h2", "h3", "figure"]):
        if node.name in ("h2", "h3"):
            section = _clean_text(node.get_text(" ", strip=True))
            continue
        img = node.find("img")
        if not img:
            continue
        candidate = str(img.get("data-src") or img.get("src") or "")
        parts = urlsplit(candidate)
        if parts.scheme != "https" or parts.netloc != "miro.medium.com" or candidate in seen:
            continue
        seen.add(candidate)
        caption = node.find("figcaption")
        images.append({
            "url": candidate,
            "caption": _clean_text(caption.get_text(" ", strip=True)) if caption else "",
            "section": section,
        })
    return images


def parse_article_html(url: str, html: str) -> dict[str, Any]:
    """Parse stable metadata and readable article text from a Medium page."""
    soup = BeautifulSoup(html, "html.parser")
    metadata = next(
        (
            item
            for item in _json_ld_objects(soup)
            if item.get("datePublished") and item.get("headline")
        ),
        None,
    )
    if not metadata:
        raise ValueError(f"Article JSON-LD not found: {url}")

    canonical_url = normalize_url(str(metadata.get("url") or url))
    article_id = str(metadata.get("identifier") or article_id_from_url(canonical_url) or "")
    article = soup.find("article")
    body = _clean_text(article.get_text(" ", strip=True)) if article else ""
    images = metadata.get("image") or []
    if isinstance(images, str):
        images = [images]
    author = metadata.get("author") or {}
    if isinstance(author, list):
        author = author[0] if author else {}

    cover_url = str(images[0]) if images else ""
    return {
        "id": article_id,
        "url": canonical_url,
        "title": _clean_text(str(metadata.get("headline", ""))),
        "description": _clean_text(str(metadata.get("description", ""))),
        "published_at": str(metadata["datePublished"]),
        "modified_at": str(metadata.get("dateModified", "")),
        "author": _clean_text(str(author.get("name", "Palantir"))) if isinstance(author, dict) else "Palantir",
        "image_url": cover_url,
        "inline_images": _html_inline_images(article, cover_url) if article else [],
        "related_links": official_links_from_html(article) if article else [],
        "source_headings": [
            _clean_text(node.get_text(" ", strip=True))
            for node in article.find_all(["h2", "h3", "h4"])
        ] if article else [],
        "body": body,
        "source_structures": extract_structures(article) if article else [],
        "analysis": None,
        "analysis_status": "pending",
    }


def parse_medium_json(url: str, raw: str) -> dict[str, Any]:
    """Parse Medium's public JSON representation for an article."""
    payload_text = raw.split("</x>", 1)[-1]
    payload = json.loads(payload_text)
    value = payload["payload"]["value"]
    published = datetime.fromtimestamp(value["firstPublishedAt"] / 1000, tz=timezone.utc)
    modified = datetime.fromtimestamp(value["latestPublishedAt"] / 1000, tz=timezone.utc)
    content = value.get("content") or {}
    body_model = content.get("bodyModel") or {}
    paragraphs = body_model.get("paragraphs") or []
    body = "\n\n".join(
        ("## " if item.get("type") in {3, 13} else "") + text
        for item in paragraphs
        if (text := _clean_text(str(item.get("text", ""))))
    )
    source_headings = [
        _clean_text(str(item.get("text", "")))
        for item in paragraphs
        if item.get("type") in {3, 13} and item.get("text")
    ]
    virtuals = value.get("virtuals") or {}
    preview = virtuals.get("previewImage") or {}
    image_id = str(preview.get("imageId", ""))
    image_url = _medium_image_url(image_id)
    inline_images: list[dict[str, str]] = []
    related_links: list[dict[str, str]] = []
    seen_links: set[str] = set()
    seen_ids = {image_id}
    section = ""
    for paragraph in paragraphs:
        if paragraph.get("type") == 3:
            section = _clean_text(str(paragraph.get("text") or ""))
        for markup in paragraph.get("markups") or []:
            label = str(paragraph.get("text") or "")[markup.get("start", 0):markup.get("end", 0)]
            link = official_product_link(str(markup.get("href") or ""), label, section)
            if link and link["url"] not in seen_links:
                related_links.append(link)
                seen_links.add(link["url"])
        if paragraph.get("type") != 4:
            continue
        metadata = paragraph.get("metadata") or {}
        current_id = str(metadata.get("id") or "")
        current_url = _medium_image_url(current_id)
        if not current_url or current_id in seen_ids:
            continue
        seen_ids.add(current_id)
        inline_images.append({"url": current_url, "caption": "", "section": section})

    return {
        "id": str(value["id"]),
        "url": normalize_url(str(value.get("canonicalUrl") or url)),
        "title": _clean_text(str(value.get("title", ""))),
        "description": _clean_text(str(content.get("subtitle") or virtuals.get("subtitle") or "")),
        "published_at": published.isoformat().replace("+00:00", "Z"),
        "modified_at": modified.isoformat().replace("+00:00", "Z"),
        "author": "Palantir",
        "image_url": image_url,
        "inline_images": inline_images,
        "related_links": related_links,
        "source_headings": source_headings,
        "body": body,
        "analysis": None,
        "analysis_status": "pending",
    }


def fetch_article(url: str, session: requests.Session | None = None) -> dict[str, Any]:
    """Fetch and parse one Palantir Blog article."""
    client = session or build_session()
    article_id = article_id_from_url(url)
    metadata_only: dict[str, Any] | None = None
    if article_id:
        try:
            api_response = client.get(f"https://medium.com/p/{article_id}?format=json", timeout=30)
            if api_response.ok and '"payload"' in api_response.text:
                api_response.encoding = "utf-8"
                article = parse_medium_json(url, api_response.text)
                if has_readable_body(article["body"]):
                    return article
                metadata_only = article
        except (requests.RequestException, ValueError, KeyError, TypeError):
            pass

    try:
        response = client.get(normalize_url(url), timeout=30)
        response.raise_for_status()
        response.encoding = "utf-8"
        article = parse_article_html(url, response.text)
    except (requests.RequestException, ValueError):
        if metadata_only is None:
            raise
        article = metadata_only
    if not has_readable_body(article["body"]):
        article["body"] = ""
    return article


def fetch_reader_text(url: str, session: requests.Session | None = None) -> str:
    """Read a public article through Jina Reader when Medium blocks CI runners."""
    client = session or build_session()
    response = client.get(f"https://r.jina.ai/{normalize_url(url)}", timeout=60)
    response.raise_for_status()
    text = _clean_text(response.text)
    if not has_readable_body(text):
        raise ValueError(f"Reader returned insufficient content: {url}")
    return text


def fetch_feed_bodies(
    session: requests.Session | None = None, tags: Iterable[str] = (),
) -> dict[str, dict[str, Any]]:
    """Read full-text entries from the publication and selected official tag feeds."""
    client = session or build_session()
    content_tag = "{http://purl.org/rss/1.0/modules/content/}encoded"
    articles = {}
    for url in [FEED_URL, *(f"{FEED_URL}/tagged/{quote(tag, safe='')}" for tag in dict.fromkeys(tags))]:
        try:
            response = client.get(url, timeout=30)
            response.raise_for_status()
            root = ElementTree.fromstring(response.content)
        except (requests.RequestException, ElementTree.ParseError) as exc:
            if url == FEED_URL:
                raise
            print(f"::warning::Tag feed unavailable ({url}): {type(exc).__name__}: {exc}")
            continue
        for item in root.findall(".//item"):
            article_id = article_id_from_url(item.findtext("link") or "")
            html = item.findtext(content_tag) or ""
            if not article_id or not html or article_id in articles:
                continue
            soup = BeautifulSoup(html, "html.parser")
            body = _clean_text(soup.get_text(" ", strip=True))
            if has_readable_body(body):
                articles[article_id] = {
                    "body": body,
                    "source_headings": [
                        _clean_text(heading.get_text(" ", strip=True))
                        for heading in soup.find_all(["h2", "h3", "h4"])
                    ],
                    "related_links": official_links_from_html(soup),
                    "source_structures": extract_structures(soup),
                }
    return articles


def publication_year(article: dict[str, Any]) -> int:
    """Return the article's actual publication year."""
    return datetime.fromisoformat(article["published_at"].replace("Z", "+00:00")).year
