# Site Source

The public site is built from this directory and the repository's `data/` index.
Do not add API keys or translated full PDFs here.

- Build: `python -m scripts.build_site`
- Output: `_site/` (ignored)
- Article URL: `/palantir-news/articles/<id>/`
- The `Publish Palantir News` workflow publishes source changes and successful
  `Update Palantir News` runs, including commits authored by the Actions bot.
- `article.html?id=<id>`, course and whitepaper links remain compatible.

For a future custom domain, change `SITE_URL` in `scripts/build_site.py`, update
README/course links, configure GitHub Pages DNS, and rebuild. No AI service is
called during site builds.
