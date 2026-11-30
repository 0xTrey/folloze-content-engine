from __future__ import annotations

import json
from pathlib import Path

from bs4 import BeautifulSoup

from artifacts import ReleaseArtifact, render_preview_html
from config import Config
from site_rendering import normalize_article_body

ROOT = Path(__file__).resolve().parents[1]


def test_article_html_sanitizer_preserves_content_and_removes_executable_markup() -> None:
    body = (
        '<h1>Article heading</h1><table><tr><th>Term</th></tr><tr><td>Value</td></tr></table>'
        '<p onclick="alert(1)"><a href="javascript:alert(2)">Unsafe link</a>'
        ' <a href="https://www.folloze.com" target="_blank">Safe link</a></p>'
        '<script>alert(3)</script><svg onload="alert(4)"></svg>'
        '<iframe src="https://attacker.invalid">hidden</iframe>'
    )

    cleaned = normalize_article_body(body)
    soup = BeautifulSoup(cleaned, "html.parser")

    assert soup.find("h2", string="Article heading") is not None
    assert soup.select_one("table thead th").get_text() == "Term"
    assert soup.select_one('a[href="https://www.folloze.com"]')["rel"] == [
        "noopener", "noreferrer"
    ]
    assert not soup.select("script, svg, iframe, [onclick]")
    assert not soup.select('a[href^="javascript:"]')
    assert "alert(3)" not in cleaned
    assert "hidden" not in cleaned


def test_preview_escapes_text_and_keeps_json_ld_inside_one_script() -> None:
    payload = "</script><script>alert(1)</script>"
    title = "Article " + payload
    artifact = ReleaseArtifact(
        title=title,
        slug="article",
        route="/insights/article",
        content_type="guide",
        body_html='<p onclick="alert(2)">Safe paragraph</p><script>alert(3)</script>',
        meta_title=title,
        meta_description="Description " + payload,
        json_ld=json.dumps({"@type": "Article", "name": payload}),
        target_keywords=["example"],
        published_date="2026-03-20",
        citation_score=80,
        word_count=100,
        canonical_url="https://example.com/insights/article",
        source_run_id="synthetic-test",
        status="release_ready",
        review_notes=[],
    )

    rendered = render_preview_html(
        artifact,
        ROOT / "site" / "templates",
        config=Config.load(ROOT / "config.yaml"),
    )
    soup = BeautifulSoup(rendered, "html.parser")

    assert len(soup.find_all("script")) == 1
    assert soup.find("h1", string=title) is not None
    assert "&lt;/script&gt;" in rendered
    assert "</script><script>" not in rendered
    assert not soup.select(".body script, .body [onclick]")
    assert json.loads(soup.find("script").string)["@graph"][0]["headline"] == title
