const REMOTE_DATA = 'https://raw.githubusercontent.com/JCURVEs/palantir-news/main/data/articles.jsonl';
const LOCAL_DATA = './articles.jsonl';

const editorialNotes = new Map([
  ['Securing Software at the Speed of AI', 'AI 개발 속도가 빨라질수록 소프트웨어를 지키는 방식도 달라져야 합니다.'],
  ['AI Sovereignty is Your Alpha: How to Avoid Transferring Your Alpha to a Hosted Model Provider', '기업의 고유한 역량을 외부 모델에 넘기지 않으려면 무엇을 직접 통제해야 할까요?'],
  ['Managing Elasticsearch Reindex at Scale: Performance, Reliability, and Observability', '대규모 재색인에서 성능, 안정성, 관측성을 함께 다루는 엔지니어링 이야기입니다.'],
  ['Connecting Agents to Decisions', '온톨로지가 데이터와 업무 로직, 실행, 보안을 어떻게 한데 묶는지 살펴봅니다.'],
  ['AI Infrastructure and Ontology', '기업용 AI의 기반을 인프라와 온톨로지의 관계에서 읽어봅니다.'],
  ['Securing Agents in Production (Agentic Runtime, #1)', '에이전트가 실제 업무에 들어갈 때 보안이 왜 핵심 과제가 되는지 짚습니다.'],
  ['Palantir and the World Food Programme', '데이터 플랫폼이 인도적 지원 업무와 만나는 초기 사례를 돌아봅니다.']
]);

const routes = {
  ontology: {
    label: '데이터가 결정이 되기까지',
    titles: [
      'AI Infrastructure and Ontology',
      'Connecting Agents to Decisions',
      'OSDK and Mobile Applications: Building with the Embedded Ontology'
    ]
  },
  agents: {
    label: '에이전트가 현장에 들어갈 때',
    titles: [
      'Securing Agents in Production (Agentic Runtime, #1)',
      'Connecting Agents to Decisions',
      'AI Sovereignty is Your Alpha: How to Avoid Transferring Your Alpha to a Hosted Model Provider'
    ]
  },
  engineering: {
    label: '규모와 안정성을 만드는 엔지니어링',
    titles: [
      'Managing Elasticsearch Reindex at Scale: Performance, Reliability, and Observability',
      'Managing and Securing VS Code Extensions at Scale',
      'Frontend Engineering at Palantir: Plotlines in Three.js'
    ]
  }
};

const topicLabels = {
  ontology: '온톨로지', agents: 'AI / 에이전트',
  engineering: '엔지니어링', operations: '현장 적용', other: '기타'
};

const yearThemes = {
  '2020': '데이터 엔지니어링과 현장 적용의 출발점',
  '2021': '기업 시스템 통합과 개발 운영',
  '2022': '산업과 인프라로 넓어진 활용',
  '2023': '의료 현장과 책임 있는 AI',
  '2024': '온톨로지와 AIP 개발 방식',
  '2025': '프로덕션 AI와 보안',
  '2026': '에이전트의 실행과 통제'
};

let articles = [];
let selectedYear = 'all';
let visibleCount = 12;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = text;
  return node;
}

function safeUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.hostname === 'blog.palantir.com' ? url.href : null;
  } catch { return null; }
}

function sourceImageUrl(value) {
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && url.hostname === 'miro.medium.com' ? url.href : null;
  } catch { return null; }
}

function dateOf(article) { return String(article.published_at || '').slice(0, 10); }
function displayDate(article) { return dateOf(article).replaceAll('-', '.'); }
function displayTitle(article) {
  return hasSummary(article)
    ? article.analysis.newsletter?.title || article.analysis.title_ko || article.title
    : article.title;
}

function topicOf(article) {
  const title = article.title.toLowerCase();
  if (/ontology|osdk|semantic layer/.test(title)) return 'ontology';
  if (/agent|aip|artificial intelligence|\bai\b|language model|model provider/.test(title)) return 'agents';
  if (/engineering|elasticsearch|reindex|security|securing|software|database|frontend|pyspark|github|scale|code|developer|infrastructure/.test(title)) return 'engineering';
  if (/manufactur|supply chain|nhs|health|construction|world food|defense|government|energy|industry|industrial|logistics|hospital/.test(title)) return 'operations';
  return 'other';
}

function linkTo(article, label, className) {
  const link = el('a', className, label);
  link.href = safeUrl(article.url) || 'https://blog.palantir.com/';
  link.target = '_blank';
  link.rel = 'noopener noreferrer';
  return link;
}

function hasSummary(article) {
  return article.analysis_status === 'complete' && Boolean(article.analysis?.summary) && /^[a-f0-9]{12}$/.test(article.id);
}

function readingLink(article, label, className) {
  if (!hasSummary(article)) return linkTo(article, label, className);
  const link = el('a', className, label);
  link.href = `./articles/${encodeURIComponent(article.id)}/`;
  return link;
}

async function fetchText(url, ms = 7000) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), ms);
  try {
    const requestUrl = url === REMOTE_DATA ? `${url}?updated=${Date.now()}` : url;
    const response = await fetch(requestUrl, { signal: controller.signal, cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.text();
  } finally { clearTimeout(timeout); }
}

async function loadArticles() {
  let text;
  try { text = await fetchText(LOCAL_DATA); }
  catch { text = await fetchText(REMOTE_DATA); }
  const rows = text.trim().split(/\r?\n/).map(line => JSON.parse(line));
  return rows.filter(item => item.title && item.published_at && safeUrl(item.url))
    .sort((a, b) => dateOf(b).localeCompare(dateOf(a)) || a.title.localeCompare(b.title));
}

function renderRecent() {
  const target = document.getElementById('recent-list');
  target.replaceChildren();
  const recent = articles.slice(0, 3);
  if (!recent.length) { target.append(el('p', 'empty', '표시할 글이 없습니다.')); return; }

  const lead = el('article', 'lead-article');
  lead.append(el('span', 'article-kicker', `${displayDate(recent[0])} · ${topicLabels[topicOf(recent[0])]}`));
  const imageUrl = sourceImageUrl(recent[0].image_url);
  if (imageUrl) {
    const image = el('img', 'lead-media');
    image.src = imageUrl;
    image.alt = `${recent[0].title} 대표 이미지`;
    image.loading = 'lazy';
    image.decoding = 'async';
    image.addEventListener('error', () => image.remove(), { once: true });
    lead.append(image);
  }
  const leadTitleLink = readingLink(recent[0], '', 'lead-title-link');
  leadTitleLink.append(el('h3', '', displayTitle(recent[0])));
  lead.append(leadTitleLink);
  lead.append(el('p', '', editorialNotes.get(recent[0].title) || recent[0].description || 'Palantir가 기술과 현장 적용의 맥락을 설명합니다.'));
  lead.append(el('span', 'article-meta', 'PALANTIR BLOG · 발행일 기준'));
  lead.append(el('div', 'lead-spacer'));
  lead.append(readingLink(recent[0], hasSummary(recent[0]) ? '한국어 글 읽기 →' : 'Palantir 블로그 보기 ↗', 'article-link'));
  target.append(lead);

  const rail = el('div', 'recent-rail');
  for (const article of recent.slice(1)) {
    const row = el('article', 'rail-article');
    row.append(el('span', 'article-kicker', `${displayDate(article)} · ${topicLabels[topicOf(article)]}`));
    const link = readingLink(article, '', '');
    link.append(el('h3', '', displayTitle(article)));
    row.append(link);
    row.append(el('p', '', editorialNotes.get(article.title) || article.description || 'Palantir가 발표한 내용을 살펴보세요.'));
    rail.append(row);
  }
  target.append(rail);
}

function renderYearTabs() {
  const years = [...new Set(articles.map(a => dateOf(a).slice(0, 4)))].sort().reverse();
  const target = document.getElementById('year-tabs');
  target.replaceChildren();
  for (const year of ['all', ...years]) {
    const button = el('button', year === selectedYear ? 'active' : '', year === 'all' ? '전체' : year);
    button.type = 'button';
    button.setAttribute('aria-pressed', String(year === selectedYear));
    button.addEventListener('click', () => {
      selectedYear = year;
      visibleCount = 12;
      renderYearTabs();
      renderList();
    });
    target.append(button);
  }
}

function renderChronicle() {
  const target = document.getElementById('chronicle-list');
  target.replaceChildren();
  const years = [...new Set(articles.map(a => dateOf(a).slice(0, 4)))].sort();
  for (const year of years) {
    const count = articles.filter(a => dateOf(a).startsWith(year)).length;
    const button = el('button', 'chronicle-row');
    button.type = 'button';
    button.setAttribute('aria-label', `${year}년 글 ${count}편 보기`);
    button.append(el('span', 'chronicle-year', year));
    button.append(el('span', 'chronicle-label', yearThemes[year] || '그해의 기술과 현장 이야기'));
    button.append(el('span', 'chronicle-count', `${count}편 ↗`));
    button.addEventListener('click', () => {
      selectedYear = year;
      visibleCount = 12;
      renderYearTabs();
      renderList();
      document.getElementById('explore').scrollIntoView({ behavior: 'smooth' });
    });
    target.append(button);
  }
}

function matches(article, query, topic) {
  const yearMatch = selectedYear === 'all' || dateOf(article).startsWith(selectedYear);
  const topicMatch = topic === 'all' || topicOf(article) === topic;
  const text = `${article.title} ${article.description || ''} ${article.analysis?.title_ko || ''}`.toLocaleLowerCase();
  return yearMatch && topicMatch && text.includes(query);
}

function renderList() {
  const query = document.getElementById('search').value.trim().toLocaleLowerCase();
  const topic = document.getElementById('topic-filter').value;
  const filtered = articles.filter(article => matches(article, query, topic));
  const target = document.getElementById('article-list');
  target.replaceChildren();
  document.getElementById('result-count').textContent = `${filtered.length.toLocaleString('ko-KR')}편`;
  if (!filtered.length) target.append(el('p', 'empty', '검색 결과가 없습니다. 다른 연도나 키워드를 선택해 보세요.'));

  for (const article of filtered.slice(0, visibleCount)) {
    const row = el('article', 'article-row');
    row.append(el('span', 'row-date', displayDate(article)));
    const main = el('div', 'row-main');
    const link = readingLink(article, '', '');
    link.append(el('h3', '', displayTitle(article)));
    main.append(link);
    if (hasSummary(article) && article.analysis?.title_ko !== article.title) {
      main.append(el('p', 'row-original', article.title));
    }
    if (hasSummary(article)) main.append(linkTo(article, 'Palantir 블로그 ↗', 'row-source-link'));
    row.append(main);
    row.append(hasSummary(article)
      ? readingLink(article, '한국어 글 보기 →', 'row-tag')
      : el('span', 'row-tag', 'Palantir 블로그 ↗'));
    target.append(row);
  }
  document.getElementById('more-button').hidden = visibleCount >= filtered.length;
}

function renderRoute(routeKey) {
  const route = routes[routeKey];
  const target = document.getElementById('route-detail');
  target.replaceChildren();
  const head = el('div', 'route-detail-head');
  head.append(el('h3', '', route.label));
  const close = el('button', 'route-detail-close', '닫기');
  close.type = 'button';
  close.addEventListener('click', () => { target.hidden = true; document.querySelector(`[data-route-target="${routeKey}"]`).focus(); });
  head.append(close);
  target.append(head);
  const list = el('div', 'route-detail-list');
  for (const title of route.titles) {
    const article = articles.find(item => item.title === title);
    if (!article) continue;
    const item = el('article', 'route-detail-item');
    item.append(readingLink(article, displayTitle(article)));
    item.append(el('p', '', `${displayDate(article)} · ${editorialNotes.get(title) || 'Palantir 공식 블로그'}`));
    list.append(item);
  }
  target.append(list);
  target.hidden = false;
  target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

async function init() {
  try {
    articles = await loadArticles();
    if (!articles.length) throw new Error('No articles');
    const oldest = dateOf(articles[articles.length - 1]).slice(0, 4);
    const latest = dateOf(articles[0]);
    document.getElementById('data-stamp').textContent = `${articles.length.toLocaleString('ko-KR')}편 · ${oldest}–${latest.slice(0, 4)} · 최근 수록 ${latest.replaceAll('-', '.')}`;
    renderRecent();
    renderChronicle();
    renderYearTabs();
    renderList();
  } catch {
    document.getElementById('data-stamp').textContent = '글 목록을 불러오지 못했습니다';
    document.getElementById('recent-list').replaceChildren(el('p', 'empty', '글 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.'));
    document.getElementById('result-count').textContent = '불러오기 실패';
  }
}

document.getElementById('search').addEventListener('input', () => { visibleCount = 12; renderList(); });
document.getElementById('topic-filter').addEventListener('change', () => { visibleCount = 12; renderList(); });
document.getElementById('more-button').addEventListener('click', () => { visibleCount += 12; renderList(); });
for (const button of document.querySelectorAll('[data-route-target]')) {
  button.addEventListener('click', () => renderRoute(button.dataset.routeTarget));
}
init();
