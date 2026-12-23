const SOURCES = [
  './articles.jsonl',
  'https://raw.githubusercontent.com/JCURVEs/palantir-news/main/data/articles.jsonl'
];

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function sourceImageUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.hostname === 'miro.medium.com' ? url.href : null;
  } catch { return null; }
}

function productMediaUrl(value, kind) {
  try {
    const url = new URL(value);
    const host = kind === 'video' ? 'videos.ctfassets.net' : 'images.ctfassets.net';
    return url.protocol === 'https:' && url.hostname === host && url.pathname.startsWith('/xrfr7uokpv1b/')
      ? url.href : null;
  } catch { return null; }
}

function productPageUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.hostname === 'www.palantir.com' ? url.href : null;
  } catch { return null; }
}

async function fetchText(url) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 7000);
  try {
    const requestUrl = url.startsWith('https://raw.githubusercontent.com/')
      ? `${url}?updated=${Date.now()}` : url;
    const response = await fetch(requestUrl, { signal: controller.signal, cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.text();
  } finally { clearTimeout(timeout); }
}

async function findArticle(id) {
  for (const source of SOURCES) {
    try {
      const data = await fetchText(source);
      const article = data.trim().split(/\r?\n/).map(line => JSON.parse(line)).find(item => item.id === id);
      if (article) return article;
    } catch { /* Try the bundled snapshot. */ }
  }
  return null;
}

function figureFor(article, item, index, className = 'summary-figure') {
  const url = sourceImageUrl(typeof item === 'string' ? item : item?.url);
  if (!url) return null;
  const figure = el('figure', className);
  const image = el('img', 'summary-image');
  image.src = url;
  image.alt = `${article.title} 관련 이미지 ${index}`;
  image.loading = 'lazy';
  image.decoding = 'async';
  image.addEventListener('error', () => figure.remove(), { once: true });
  figure.append(image);
  const label = typeof item === 'string' ? '' : item.caption || '';
  if (label) figure.append(el('figcaption', '', label));
  return figure;
}

function appendProductMedia(target, items) {
  if (!items.length) return;
  const sourceUrl = productPageUrl(items[0].source_url);
  if (sourceUrl) {
    const source = el('a', 'product-media-source', `Palantir ${items[0].source_title || '제품 자료'}`);
    source.href = sourceUrl;
    source.target = '_blank';
    source.rel = 'noopener noreferrer';
    target.append(source);
  }
  for (const item of items) {
    const url = productMediaUrl(item.url, item.kind);
    if (!url) continue;
    const figure = el('figure', 'summary-figure product-media');
    if (item.kind === 'video') {
      const video = el('video', 'product-video');
      video.src = url;
      video.controls = true;
      video.preload = 'metadata';
      video.playsInline = true;
      figure.append(video);
    } else {
      const image = el('img', 'summary-image');
      image.src = url;
      image.alt = item.caption || 'Palantir 제품 도해';
      image.loading = 'lazy';
      image.decoding = 'async';
      image.addEventListener('error', () => figure.remove(), { once: true });
      figure.append(image);
    }
    figure.append(el('figcaption', '', item.caption || items[0].source_title || 'Palantir 제품 자료'));
    target.append(figure);
  }
}

function highlightedParagraph(value, highlights, boldTerms = []) {
  const paragraph = el('p');
  const matches = [];
  for (const sentence of highlights) {
    let offset = 0;
    while ((offset = value.indexOf(sentence, offset)) !== -1) {
      matches.push({ start: offset, end: offset + sentence.length, kind: 'mark' });
      offset += sentence.length;
    }
  }
  const marked = matches.slice();
  for (const term of boldTerms) {
    let offset = 0;
    while ((offset = value.indexOf(term, offset)) !== -1) {
      const end = offset + term.length;
      if (!marked.some(match => offset < match.end && end > match.start)) {
        matches.push({ start: offset, end, kind: 'strong' });
      }
      offset = end;
    }
  }
  matches.sort((a, b) => a.start - b.start || (a.kind !== 'mark') - (b.kind !== 'mark') || b.end - a.end);
  let cursor = 0;
  for (const match of matches) {
    if (match.start < cursor) continue;
    paragraph.append(document.createTextNode(value.slice(cursor, match.start)));
    paragraph.append(el(match.kind, match.kind === 'mark' ? 'newsletter-mark' : 'newsletter-bold', value.slice(match.start, match.end)));
    cursor = match.end;
  }
  paragraph.append(document.createTextNode(value.slice(cursor)));
  return paragraph;
}

const mediaStopwords = new Set([
  'about', 'and', 'building', 'data', 'for', 'foundry', 'from',
  'how', 'image', 'palantir', 'technology', 'the', 'this', 'using',
  'what', 'with', 'your'
]);

function mediaTokens(value) {
  return new Set((String(value || '').toLowerCase().match(/[a-z][a-z0-9-]{3,}/g) || [])
    .filter(token => !mediaStopwords.has(token)));
}

function sharedTerms(left, right) {
  return [...left].filter(token => right.has(token)).length;
}

function imagePlacements(newsletter, images) {
  const sections = newsletter.sections || [];
  const candidates = sections.map(() => []);
  images.forEach((item, index) => {
    const label = item?.section || '';
    const tokens = mediaTokens(`${label} ${item?.caption || ''}`);
    const scores = sections.map(section => {
      if (label && section.source_heading && label.toLowerCase() === section.source_heading.toLowerCase()) return 100;
      return sharedTerms(tokens, mediaTokens(`${section.heading || ''} ${(section.paragraphs || []).join(' ')}`));
    });
    const best = Math.max(0, ...scores);
    if (best > 0) candidates[scores.indexOf(best)].push({ item, index });
  });

  const placed = new Map();
  sections.forEach((section, sectionIndex) => {
    const paragraphs = section.paragraphs || [];
    const available = paragraphs.map((_, index) => index);
    for (const image of candidates[sectionIndex]) {
      if (!available.length) break;
      const tokens = mediaTokens(image.item.caption || '');
      const paragraphIndex = available.reduce((best, index) =>
        sharedTerms(tokens, mediaTokens(paragraphs[index])) > sharedTerms(tokens, mediaTokens(paragraphs[best]))
          ? index : best, available[0]);
      placed.set(`${sectionIndex}:${paragraphIndex}`, image);
      available.splice(available.indexOf(paragraphIndex), 1);
    }
  });
  return placed;
}

function summaryParagraphs(summary) {
  return String(summary || '').trim().split(/(?<=[.!?])\s+/).filter(Boolean);
}

function legacyImagePlacements(article, paragraphs, images) {
  const seen = new Set(article.image_url ? [sourceImageUrl(article.image_url)] : []);
  const placed = new Map();
  for (const match of article.legacy_image_placements || []) {
    const paragraphIndex = match?.paragraph_index;
    const imageIndex = match?.image_index;
    if (!Number.isInteger(paragraphIndex) || !Number.isInteger(imageIndex)) continue;
    if (paragraphIndex < 0 || paragraphIndex >= paragraphs.length || imageIndex < 0 || imageIndex >= images.length) continue;
    const item = images[imageIndex];
    const url = sourceImageUrl(item?.url);
    if (!url || seen.has(url) || placed.has(paragraphIndex)) continue;
    placed.set(paragraphIndex, item);
    seen.add(url);
  }
  return placed;
}

function renderNewsletter(content, article, newsletter) {
  content.classList.add('newsletter-content');
  const highlights = Array.isArray(newsletter.highlights)
    ? newsletter.highlights.filter(sentence => typeof sentence === 'string' && sentence.trim()).slice(0, 3)
    : [];
  const boldTerms = Array.isArray(newsletter.bold_terms)
    ? newsletter.bold_terms.filter(term => typeof term === 'string' && term.length >= 2).slice(0, 6)
    : [];
  const lead = el('div', 'newsletter-lead');
  for (const paragraph of newsletter.lead || []) {
    if (typeof paragraph === 'string') lead.append(highlightedParagraph(paragraph, highlights, boldTerms));
  }
  content.append(lead);

  const cover = figureFor(article, article.image_url, 0, 'summary-figure newsletter-cover');
  if (cover) content.append(cover);

  const images = Array.isArray(article.inline_images) ? article.inline_images : [];
  const productMedia = Array.isArray(article.related_media) ? article.related_media : [];
  const placements = imagePlacements(newsletter, images);
  for (const [sectionIndex, section] of (newsletter.sections || []).entries()) {
    if (!section || typeof section.heading !== 'string') continue;
    const block = el('section', 'newsletter-section');
    block.append(el('h2', '', section.heading));
    const matchingProduct = productMedia.filter(item => item?.section === section.heading);
    let productIndex = 0;
    for (const [paragraphIndex, paragraph] of (section.paragraphs || []).entries()) {
      if (typeof paragraph !== 'string') continue;
      block.append(highlightedParagraph(paragraph, highlights, boldTerms));
      const image = placements.get(`${sectionIndex}:${paragraphIndex}`);
      if (image) {
        const figure = figureFor(article, image.item, image.index + 1);
        if (figure) block.append(figure);
      } else if (productIndex < matchingProduct.length) {
        appendProductMedia(block, [matchingProduct[productIndex++]]);
      }
    }
    for (const evidence of section.evidence || []) {
      const table = el('table', 'evidence-table');
      table.append(el('caption', '', evidence.title));
      const head = el('thead');
      const header = el('tr');
      for (const label of evidence.columns || []) {
        const cell = el('th', '', label);
        cell.scope = 'col';
        header.append(cell);
      }
      head.append(header);
      table.append(head);
      const body = el('tbody');
      for (const row of evidence.rows || []) {
        const line = el('tr');
        row.forEach((value, index) => {
          const cell = el(index === 0 ? 'th' : 'td', '', value);
          if (index === 0) cell.scope = 'row';
          line.append(cell);
        });
        body.append(line);
      }
      table.append(body);
      const scroll = el('div', 'evidence-scroll');
      scroll.tabIndex = 0;
      scroll.setAttribute('role', 'region');
      scroll.setAttribute('aria-label', evidence.title);
      scroll.append(table);
      block.append(scroll);
      if (evidence.note) block.append(el('p', 'evidence-note', evidence.note));
    }
    content.append(block);
  }

  const closing = el('section', 'newsletter-closing');
  closing.append(el('h2', '', newsletter.insight || newsletter.closing || ''));
  content.append(closing);
}

function renderArticle(article) {
  const target = document.getElementById('summary-article');
  target.replaceChildren();
  if (!article || article.analysis_status !== 'complete' || !article.analysis?.summary) {
    target.append(el('p', 'summary-error', '이 글의 한국어 요약은 아직 준비되지 않았습니다.'));
    return;
  }

  const original = new URL(article.url);
  if (original.protocol !== 'https:' || original.hostname !== 'blog.palantir.com') {
    target.append(el('p', 'summary-error', 'Palantir 블로그 주소를 확인할 수 없습니다.'));
    return;
  }

  const newsletter = article.analysis.newsletter;
  const content = el('div', 'summary-content');
  const meta = el('div', 'summary-meta');
  meta.append(el('span', 'summary-kicker', newsletter ? 'PALANTIR NEWS LETTER' : '한국어 요약'));
  meta.append(el('span', '', String(article.published_at).slice(0, 10).replaceAll('-', '.')));
  content.append(meta);
  content.append(el('h1', 'summary-title', newsletter?.title || article.analysis.title_ko || article.title));
  if (newsletter?.dek) content.append(el('p', 'newsletter-dek', newsletter.dek));
  content.append(el('p', 'summary-original', `Palantir 공식 블로그 · ${article.title}`));

  if (newsletter) {
    renderNewsletter(content, article, newsletter);
  } else {

  const cover = figureFor(article, article.image_url, 0, 'summary-figure');
  if (cover) content.append(cover);

  const summary = el('section', 'summary-section');
  summary.append(el('h2', '', '핵심 요약'));
  const paragraphs = summaryParagraphs(article.analysis.summary);
  const images = Array.isArray(article.inline_images) ? article.inline_images : [];
  const placements = legacyImagePlacements(article, paragraphs, images);
  paragraphs.forEach((paragraph, index) => {
    summary.append(el('p', '', paragraph));
    const item = placements.get(index);
    if (item) {
      const figure = figureFor(article, item, images.indexOf(item) + 1);
      if (figure) summary.append(figure);
    }
  });
  content.append(summary);

  if (Array.isArray(article.analysis.key_points) && article.analysis.key_points.length) {
    const points = el('section', 'summary-section');
    points.append(el('h2', '', '핵심 내용'));
    const list = el('ol', 'summary-points');
    for (const point of article.analysis.key_points) {
      if (typeof point === 'string' && point.trim()) list.append(el('li', '', point));
    }
    points.append(list);
    content.append(points);
  }

  if (article.analysis.technical_detail) {
    const technical = el('section', 'summary-section');
    technical.append(el('h2', '', '기술과 적용 흐름'));
    technical.append(el('p', '', article.analysis.technical_detail));
    content.append(technical);
  }

  if (article.analysis.easy_explainer) {
    const plain = el('section', 'summary-section');
    plain.append(el('h2', '', '쉽게 보면'));
    plain.append(el('p', '', article.analysis.easy_explainer));
    content.append(plain);
  }
  }

  const source = el('div', 'summary-source');
  const link = el('a', '', 'Palantir 공식 글 보기 ↗');
  link.href = original.href;
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  source.append(link);
  source.append(el('p', '', 'Palantir의 기술 설명을 바탕으로 재구성한 독립 해설입니다. 세부 사실과 수치는 Palantir 공식 블로그에서 확인할 수 있습니다.'));
  content.append(source);
  target.append(content);
  document.title = `${newsletter?.title || article.analysis.title_ko || article.title} | Palantir News`;
}

const id = new URLSearchParams(location.search).get('id');
if (!id || !/^[a-f0-9]{12}$/.test(id)) {
  renderArticle(null);
} else {
  findArticle(id).then(renderArticle).catch(() => renderArticle(null));
}
