const WHITEPAPER_SOURCES = [
  './whitepapers/autoresearch.json',
  'https://raw.githubusercontent.com/JCURVEs/palantir-news/main/data/whitepapers/autoresearch.json'
];

function node(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (value != null) element.textContent = value;
  return element;
}

function safePaperUrl(value) {
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:' || url.hostname !== 'www.palantir.com' || !url.pathname.endsWith('.pdf')) return null;
    return url.href;
  } catch { return null; }
}

async function loadPaper() {
  for (const source of WHITEPAPER_SOURCES) {
    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 7000);
      let response;
      try { response = await fetch(source, { signal: controller.signal, cache: 'no-store' }); }
      finally { clearTimeout(timeout); }
      if (!response.ok) continue;
      const paper = await response.json();
      if (paper.slug === 'autoresearch' && safePaperUrl(paper.source_url) && Array.isArray(paper.sections) && paper.sections.length) return paper;
    } catch { /* Use the bundled copy when GitHub is unavailable. */ }
  }
  throw new Error('Whitepaper unavailable');
}

function richParagraph(value, highlights, terms) {
  const paragraph = node('p');
  const matches = [];
  for (const [kind, values] of [['mark', highlights], ['strong', terms]]) {
    for (const phrase of values) {
      if (typeof phrase !== 'string' || !phrase) continue;
      let offset = 0;
      while ((offset = value.indexOf(phrase, offset)) !== -1) {
        matches.push({ start: offset, end: offset + phrase.length, kind });
        offset += phrase.length;
      }
    }
  }
  matches.sort((a, b) => a.start - b.start || b.end - a.end || (a.kind === 'mark' ? -1 : 1));
  let cursor = 0;
  for (const match of matches) {
    if (match.start < cursor) continue;
    paragraph.append(document.createTextNode(value.slice(cursor, match.start)));
    paragraph.append(node(match.kind, match.kind === 'mark' ? 'paper-mark' : 'paper-bold', value.slice(match.start, match.end)));
    cursor = match.end;
  }
  paragraph.append(document.createTextNode(value.slice(cursor)));
  return paragraph;
}

function renderTable(table) {
  if (!Array.isArray(table.headers) || !Array.isArray(table.rows)) return null;
  const wrap = node('div', 'paper-table-wrap');
  wrap.tabIndex = 0;
  wrap.setAttribute('role', 'region');
  wrap.setAttribute('aria-label', table.caption || '백서 비교 표');
  const element = node('table', 'paper-table');
  const head = node('thead');
  const headRow = node('tr');
  for (const value of table.headers) headRow.append(node('th', '', String(value)));
  head.append(headRow);
  element.append(head);
  const body = node('tbody');
  for (const values of table.rows) {
    if (!Array.isArray(values) || values.length !== table.headers.length) continue;
    const row = node('tr');
    for (const value of values) row.append(node('td', '', String(value)));
    body.append(row);
  }
  element.append(body);
  if (table.caption) element.append(node('caption', '', table.caption));
  wrap.append(element);
  return wrap;
}

function renderCompanion(companion) {
  if (!companion || !Array.isArray(companion.diagrams) || !Array.isArray(companion.tables)) return null;
  const section = node('section', 'paper-companion');
  section.id = 'korean-companion';
  section.append(node('span', 'paper-section-number', 'KOREAN COMPANION'));
  section.append(node('h2', '', companion.title));
  section.append(node('p', 'paper-companion-intro', companion.description));
  for (const diagram of companion.diagrams) {
    if (!/^[a-z0-9-]+\.svg$/.test(diagram.file)) continue;
    const figure = node('figure', 'paper-diagram');
    const image = node('img');
    image.src = `./assets/${diagram.file}`;
    image.alt = diagram.alt || '';
    image.loading = 'lazy';
    image.decoding = 'async';
    figure.append(image, node('figcaption', '', diagram.caption));
    section.append(figure);
  }
  for (const [index, table] of companion.tables.entries()) {
    const rendered = renderTable(table);
    if (!rendered) continue;
    if (index === 1) rendered.classList.add('paper-eval-table');
    section.append(rendered);
  }
  if (companion.note) section.append(node('aside', 'paper-note', companion.note));
  return section;
}

function renderPaper(paper) {
  const root = document.getElementById('paper-root');
  root.replaceChildren();
  const sourceUrl = safePaperUrl(paper.source_url);
  if (!sourceUrl) throw new Error('Invalid source URL');
  const header = node('header', 'paper-header');
  header.append(node('p', 'paper-eyebrow', paper.eyebrow));
  header.append(node('h1', 'paper-title', paper.title));
  header.append(node('p', 'paper-subtitle', paper.subtitle));
  header.append(node('p', 'paper-meta', paper.reading_label));
  const abstract = node('div', 'paper-abstract');
  abstract.append(node('h2', '', '이 글의 요지'));
  abstract.append(node('p', '', paper.abstract));
  header.append(abstract);
  if (paper.companion) {
    const actions = node('div', 'paper-actions');
    const companionLink = node('a', 'paper-action-primary', '한글판 도해·표 보기 ↓');
    companionLink.href = '#korean-companion';
    const pdfLink = node('a', 'paper-action-secondary', 'Palantir 백서 PDF ↗');
    pdfLink.href = sourceUrl;
    pdfLink.target = '_blank';
    pdfLink.rel = 'noopener noreferrer';
    actions.append(companionLink, pdfLink);
    header.append(actions);
  }
  root.append(header);

  const layout = node('div', 'paper-layout');
  const toc = node('nav', 'paper-toc');
  toc.setAttribute('aria-label', '백서 해설 목차');
  toc.append(node('h2', '', 'CONTENTS'));
  const tocLinks = node('div', 'paper-toc-links');
  const body = node('article', 'paper-body');
  const lead = node('div', 'paper-lead');
  const highlights = Array.isArray(paper.highlights) ? paper.highlights : [];
  const terms = Array.isArray(paper.bold_terms) ? paper.bold_terms : [];
  for (const paragraph of paper.lead || []) lead.append(richParagraph(paragraph, highlights, terms));
  body.append(lead);
  const companion = renderCompanion(paper.companion);
  if (companion) body.append(companion);

  paper.sections.forEach((section, index) => {
    const id = `section-${index + 1}`;
    const link = node('a', '', `${String(index + 1).padStart(2, '0')}  ${section.heading}`);
    link.href = `#${id}`;
    tocLinks.append(link);
    const part = node('section', 'paper-section');
    part.id = id;
    part.append(node('span', 'paper-section-number', String(index + 1).padStart(2, '0')));
    part.append(node('h2', '', section.heading));
    for (const paragraph of section.paragraphs || []) part.append(richParagraph(paragraph, highlights, terms));
    if (section.table) {
      const table = renderTable(section.table);
      if (table) part.append(table);
    }
    if (section.note) part.append(node('aside', 'paper-note', section.note));
    if (Array.isArray(section.source_pages) && section.source_pages.length) {
      const pages = node('p', 'paper-pages');
      pages.append(document.createTextNode('Palantir 백서 '));
      section.source_pages.forEach((page, pageIndex) => {
        if (pageIndex) pages.append(document.createTextNode(' · '));
        const source = node('a', '', `p.${page}`);
        source.href = `${sourceUrl}#page=${page}`;
        source.target = '_blank';
        source.rel = 'noopener noreferrer';
        pages.append(source);
      });
      part.append(pages);
    }
    body.append(part);
  });
  toc.append(tocLinks);
  layout.append(toc, body);
  root.append(layout);
  const source = node('div', 'paper-source');
  const button = node('a', '', 'Palantir 백서 보기 ↗');
  button.href = sourceUrl;
  button.target = '_blank';
  button.rel = 'noopener noreferrer';
  source.append(button, node('p', '', paper.disclaimer));
  body.append(source);
  document.title = `${paper.title} | Palantir News`;
}

const slug = new URLSearchParams(location.search).get('paper');
if (slug !== 'autoresearch') {
  document.getElementById('paper-root').replaceChildren(node('p', 'paper-error', '해당 백서 해설을 찾을 수 없습니다.'));
} else {
  loadPaper().then(renderPaper).catch(() => {
    document.getElementById('paper-root').replaceChildren(node('p', 'paper-error', '백서 해설을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.'));
  });
}
