const DATA_BASE = 'https://raw.githubusercontent.com/JCURVEs/palantir-news/main/data/';
const trackId = new URLSearchParams(location.search).get('track') || 'delta';
const root = document.getElementById('course-content');

function node(tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (value != null) element.textContent = value;
  return element;
}

async function loadText(file) {
  for (const url of [`./${file}`, `${DATA_BASE}${file}?v=${Date.now()}`]) {
    try {
      const response = await fetch(url, { cache: 'no-store' });
      if (response.ok) return await response.text();
    } catch { /* Fall back to the bundled copy. */ }
  }
  throw new Error('글 데이터를 불러오지 못했습니다.');
}

function ready(article) {
  return article?.analysis_status === 'complete' && Boolean(article.analysis?.newsletter);
}

function renderSteps(steps, articleMap, courseId) {
  const list = node('div', 'course-steps');
  for (const [index, step] of steps.entries()) {
    const article = articleMap.get(step.article_id);
    if (!ready(article)) continue;
    const row = node('article', 'course-step');
    row.append(node('span', 'course-number', String(index + 1).padStart(2, '0')));
    const body = node('div');
    if (step.stage) body.append(node('p', 'course-stage', step.stage));
    const link = node('a');
    link.href = `./articles/${encodeURIComponent(article.id)}/`;
    link.append(node('h3', '', article.analysis.newsletter.title || article.analysis.title_ko || article.title));
    body.append(link, node('p', 'course-why', step.why));
    body.append(node('p', 'course-date', `${String(article.published_at).slice(0, 10)} 발표`));
    row.append(body);
    const control = node('label', 'course-check');
    const check = node('input');
    check.type = 'checkbox';
    check.setAttribute('aria-label', `${article.title} 읽음 표시`);
    const key = `palantir-course:${courseId}:${article.id}`;
    try { check.checked = localStorage.getItem(key) === '1'; } catch { /* Private browsing may block storage. */ }
    check.addEventListener('change', () => {
      try { localStorage.setItem(key, check.checked ? '1' : '0'); } catch { /* Keep the current view usable. */ }
      updateProgress();
    });
    control.append(check);
    row.append(control);
    list.append(row);
  }
  if (!list.children.length) list.append(node('p', 'course-empty', '준비된 한국어 글이 없습니다.'));
  return list;
}

function updateProgress() {
  const checks = [...root.querySelectorAll('.course-check input')];
  const progress = root.querySelector('.course-progress');
  if (progress) progress.textContent = `${checks.filter(input => input.checked).length} / ${checks.length}편 읽음`;
}

async function main() {
  try {
    const [courseText, articleText] = await Promise.all([loadText('reading_courses.json'), loadText('articles.jsonl')]);
    const courses = JSON.parse(courseText);
    const track = courses.tracks.find(item => item.id === trackId);
    if (!track) throw new Error('해당 코스를 찾을 수 없습니다.');
    const articleMap = new Map(articleText.split(/\r?\n/).filter(Boolean).map(line => { const item = JSON.parse(line); return [item.id, item]; }));
    document.title = `${track.role} | Palantir News`;
    root.replaceChildren();
    const header = node('header', 'course-header');
    header.append(node('span', 'course-role', `${track.team} / ${track.role}`));
    header.append(node('h1', '', track.title));
    header.append(node('p', '', track.question));
    const source = node('a', 'course-source', 'Palantir 직무 설명 ↗');
    source.href = track.role_url;
    source.target = '_blank';
    source.rel = 'noopener noreferrer';
    header.append(source);
    root.append(header);
    const nav = node('nav', 'course-nav');
    nav.setAttribute('aria-label', '직무별 코스');
    for (const item of courses.tracks) {
      const link = node('a', '', item.role);
      link.href = `./course.html?track=${encodeURIComponent(item.id)}`;
      if (item.id === track.id) link.setAttribute('aria-current', 'page');
      nav.append(link);
    }
    root.append(nav, node('p', 'course-intro', courses.intro), node('p', 'course-progress'));
    for (const [title, description, steps, courseId] of [
      [courses.foundation.title, '모든 직무가 함께 알아야 할 개념', courses.foundation.steps, 'foundation'],
      [track.role, track.question, track.steps, track.id]
    ]) {
      const section = node('section', 'course-module');
      section.append(node('h2', '', title), node('p', '', description), renderSteps(steps, articleMap, courseId));
      root.append(section);
    }
    updateProgress();
  } catch (error) {
    root.replaceChildren(node('p', 'course-empty', error.message));
  }
}

main();
