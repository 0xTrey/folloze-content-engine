from __future__ import annotations

import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from artifacts import ReleaseArtifact, confined_path, load_release_artifact
from config import Config
from exceptions import ArtifactSchemaError

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("slug", "route"),
    [
        ("../outside", "/insights/outside"),
        ("safe", "/insights/../outside"),
        ("safe", "//outside"),
    ],
)
def test_release_artifact_rejects_unsafe_publication_identity(
    tmp_path: Path, slug: str, route: str
):
    artifact = {
        "title": "Synthetic article",
        "slug": slug,
        "route": route,
        "content_type": "guide",
        "body_html": "<p>Synthetic body</p>",
        "meta_title": "Synthetic article",
        "meta_description": "Synthetic description",
        "json_ld": '{"@type":"Article"}',
        "target_keywords": ["synthetic"],
        "published_date": "2026-03-20",
        "citation_score": 80,
        "word_count": 100,
        "canonical_url": "https://example.com/insights/safe",
        "source_run_id": "synthetic-test",
        "status": "release_ready",
        "review_notes": [],
    }
    path = tmp_path / "artifact.json"
    path.write_text(json.dumps(artifact))

    with pytest.raises(ArtifactSchemaError):
        load_release_artifact(path)


def test_confined_publication_path_rejects_traversal_and_symlinks(tmp_path: Path):
    published = tmp_path / "published"
    published.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("{}")
    (published / "linked.json").symlink_to(outside)

    with pytest.raises(ValueError, match="escapes"):
        confined_path(published, "../outside.json")
    with pytest.raises(ValueError, match="escapes"):
        confined_path(published, "linked.json")


def test_confined_publication_path_rejects_symlinked_root(tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    published = tmp_path / "published"
    published.symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="real directory"):
        confined_path(published, "article.json")


@pytest.mark.parametrize("linked", ["published", "index", "social-briefs", "latest"])
def test_promotion_rejects_symlinked_fixed_outputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, linked: str
):
    script = runpy.run_path(str(ROOT / "scripts" / "promote-artifact.py"))
    main = script["main"]
    site_dir = tmp_path / "site"
    site_dir.mkdir()
    published_dir = site_dir / "published"
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    sentinel = outside_dir / "sentinel.json"
    sentinel.write_text("unchanged")

    if linked == "published":
        published_dir.symlink_to(outside_dir, target_is_directory=True)
    else:
        published_dir.mkdir()
    if linked == "index":
        (published_dir / "index.json").symlink_to(sentinel)
    if linked == "social-briefs":
        (published_dir / "social-briefs").symlink_to(outside_dir, target_is_directory=True)
    if linked == "latest":
        social_dir = published_dir / "social-briefs"
        social_dir.mkdir()
        (social_dir / "latest.json").symlink_to(sentinel)

    artifact_path = tmp_path / "artifact.json"
    artifact_path.write_text("{}")
    if linked in {"social-briefs", "latest"}:
        (tmp_path / "social-brief.json").write_text("{}")

    artifact = ReleaseArtifact(
        title="Synthetic article", slug="safe", route="/insights/safe", content_type="guide",
        body_html="<p>Synthetic body</p>", meta_title="Synthetic article",
        meta_description="Synthetic description", json_ld='{"@type":"Article"}',
        target_keywords=["synthetic"], published_date="2026-03-20", citation_score=80,
        word_count=100, canonical_url="https://example.com/insights/safe",
        source_run_id="synthetic-test", status="release_ready", review_notes=[],
    )
    main.__globals__.update(
        ROOT=tmp_path,
        Config=SimpleNamespace(load=lambda _path: SimpleNamespace(site=SimpleNamespace(origin="https://example.com"))),
        load_release_artifact=lambda _path: artifact,
        retarget_release_artifact=lambda value, _config: value,
    )
    monkeypatch.setattr(sys, "argv", ["promote-artifact.py", "--artifact", str(artifact_path)])

    with pytest.raises(ValueError, match="escapes"):
        main()

    assert sentinel.read_text() == "unchanged"
    assert set(outside_dir.iterdir()) == {sentinel}
    assert not (published_dir / "safe.json").exists()


def test_site_builder_rejects_unsafe_routes_and_index_paths(tmp_path: Path):
    builder = runpy.run_path(str(ROOT / "scripts" / "build-site.py"))
    write_route = builder["_write_route"]
    load_entries = builder["_load_entries"]
    output_dir = tmp_path / "dist"
    output_dir.mkdir()
    published_dir = tmp_path / "published"
    published_dir.mkdir()
    load_entries.__globals__["author_profile"] = lambda _config: {}

    with pytest.raises(ValueError, match="safe absolute site path"):
        write_route(output_dir, "/../../outside", "injected")
    assert not (tmp_path / "outside" / "index.html").exists()

    with pytest.raises(ValueError, match="path must match its slug"):
        load_entries(
            [{"slug": "safe", "path": "../../outside.json"}],
            published_dir,
            Config.load(ROOT / "config.yaml"),
        )
