"""End-to-end test: run a real `mkdocs build` on the example site.

Builds the bundled ``example/`` site in both ``use_directory_urls`` modes and
asserts the generated HTML contains the converted Carve output wrapped in the
theme, that the Markdown page still builds, and that nav links resolve.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(__file__)
EXAMPLE = os.path.normpath(os.path.join(HERE, "..", "example"))


def _build(work_dir, use_directory_urls):
    """Build a copy of the example site under ``work_dir``; return the site path."""
    example = work_dir / "example"
    shutil.copytree(EXAMPLE, example)
    config = example / "mkdocs.yml"
    if not use_directory_urls:
        with config.open("a", encoding="utf-8") as handle:
            handle.write("\nuse_directory_urls: false\n")
    site_dir = str(work_dir / "site")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "mkdocs",
            "build",
            "--strict",
            "-f",
            str(config),
            "--site-dir",
            site_dir,
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"mkdocs build failed:\n{result.stderr}"
    return site_dir


def _read(site_dir, rel):
    with open(os.path.join(site_dir, rel), encoding="utf-8") as fh:
        return fh.read()


@pytest.fixture(scope="module")
def site_dir_dirurls(tmp_path_factory):
    return _build(tmp_path_factory.mktemp("build"), use_directory_urls=True)


@pytest.fixture(scope="module")
def site_dir_flat(tmp_path_factory):
    return _build(tmp_path_factory.mktemp("build"), use_directory_urls=False)


def test_directory_urls_pages_exist(site_dir_dirurls):
    for rel in ["index.html", "about/index.html", "guide/intro/index.html", "markdown-page/index.html"]:
        assert os.path.exists(os.path.join(site_dir_dirurls, rel)), rel


def test_directory_urls_homepage_content_and_theme(site_dir_dirurls):
    html = _read(site_dir_dirurls, "index.html")
    assert "<html" in html  # wrapped by the theme
    assert "Carve in MkDocs" in html
    assert "<strong>mkdocs-carve</strong>" in html
    assert "<table>" in html
    assert "<li>Carve supports lists</li>" in html
    assert 'class="permalink"' in html


def test_directory_urls_nested_and_md(site_dir_dirurls):
    guide = _read(site_dir_dirurls, "guide/intro/index.html")
    assert "Guide Introduction" in guide
    assert "<table>" in guide
    md = _read(site_dir_dirurls, "markdown-page/index.html")
    assert "Plain Markdown Page" in md
    assert "<strong>Markdown</strong>" in md


def test_directory_urls_nav_links_resolve(site_dir_dirurls):
    html = _read(site_dir_dirurls, "index.html")
    assert 'href="about/"' in html
    assert 'href="guide/intro/"' in html
    assert 'href="markdown-page/"' in html


def test_flat_pages_exist(site_dir_flat):
    for rel in ["index.html", "about.html", "guide/intro.html", "markdown-page.html"]:
        assert os.path.exists(os.path.join(site_dir_flat, rel)), rel


def test_flat_content_and_nav(site_dir_flat):
    html = _read(site_dir_flat, "index.html")
    assert "Carve in MkDocs" in html
    assert 'href="about.html"' in html
    assert 'href="guide/intro.html"' in html
    about = _read(site_dir_flat, "about.html")
    assert "About" in about


def test_symbols_resolve_in_a_real_build(site_dir_dirurls):
    """The example site's `symbols: symbols.json` and `emoji: unicode`.

    The file form is the one worth building for real: its path is resolved
    relative to `mkdocs.yml`, which no unit test can prove is the path MkDocs
    actually hands over.
    """
    html = _read(site_dir_dirurls, "index.html")
    assert '<abbr title="Carve">CRV</abbr>' in html
    assert "\U0001f604" in html  # :smile:, through the emoji database
    assert ":crv:" not in html  # nothing left literal


def test_native_header_cells_render_a_table_head(site_dir_dirurls):
    """The example tables use native `|=` header cells, not a GFM separator row."""
    html = _read(site_dir_dirurls, "index.html")
    assert '<th scope="col">feature</th>' in html
    guide = _read(site_dir_dirurls, "guide/intro/index.html")
    assert '<th scope="col">description</th>' in guide
