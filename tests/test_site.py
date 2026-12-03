import json
from pathlib import Path

from bs4 import BeautifulSoup

from scripts.build_site import ROOT, SITE_URL, article_page, build, eligible, safe_content


def article():
    rows = [json.loads(line) for line in (ROOT / 'data/articles.jsonl').read_text(encoding='utf-8').splitlines()]
    return next(row for row in rows if row['id'] == '399bd1a5971b')


def test_static_article_has_complete_body_and_metadata():
    row = article()
    template = (ROOT / 'site/article.html').read_text(encoding='utf-8')
    dom = BeautifulSoup(article_page(row, template, SITE_URL), 'html.parser')
    newsletter = row['analysis']['newsletter']
    assert newsletter['lead'][0] in dom.get_text()
    assert newsletter['insight'] in dom.select_one('.newsletter-closing h2').get_text()
    assert dom.find('link', rel='canonical')['href'].endswith('/articles/399bd1a5971b/')
    assert dom.find('meta', property='og:title')['content'] == newsletter['title']
    assert dom.find('base')['href'] == '../../'
    assert not dom.find('script')
    assert len(dom.find_all('h1')) == 1
    assert '핵심 인사이트' not in dom.get_text()
    assert '수집일:' not in dom.get_text()
    assert not dom.select('.newsletter-closing img')


def test_pending_and_invalid_ids_never_publish():
    row = article()
    assert eligible(row)
    assert not eligible({**row, 'id': '../../escape'})
    assert not eligible({**row, 'analysis_status': 'pending'})
    assert not eligible({**row, 'analysis': None})


def test_rich_text_is_safe_and_retains_highlighting():
    dom = safe_content('<script>alert(1)</script><mark>중요</mark><img src="javascript:bad" onerror="bad">')
    assert not dom.find('script')
    assert dom.mark['class'] == 'newsletter-mark'
    assert 'src' not in dom.img.attrs
    assert 'onerror' not in dom.img.attrs


def test_build_contains_local_data_routes_courses_and_whitepaper(tmp_path):
    output = tmp_path / 'public'
    result = build(output)
    assert result['articles'] > 100
    assert (output / 'articles/399bd1a5971b/index.html').is_file()
    assert (output / 'course.html').is_file()
    assert (output / 'whitepapers/autoresearch.json').is_file()
    assert (output / 'articles.jsonl').read_bytes() == (ROOT / 'data/articles.jsonl').read_bytes()
    sitemap = (output / 'sitemap.xml').read_text(encoding='utf-8')
    assert f'{SITE_URL}/articles/399bd1a5971b/' in sitemap
    assert (output / '.nojekyll').is_file()
    assert './articles/${encodeURIComponent(article.id)}/' in (output / 'app.js').read_text(encoding='utf-8')


def test_build_cannot_overwrite_repository():
    import pytest
    with pytest.raises(ValueError):
        build(ROOT)
