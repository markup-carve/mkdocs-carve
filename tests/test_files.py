"""Destinations of Carve pages: URL quoting and dirty builds."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from mkdocs.config import load_config
from mkdocs.structure.files import get_files


def _files(tmp_path, names, extra=""):
    for name in names:
        path = tmp_path / "docs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name}\n", encoding="utf-8")
    config_file = tmp_path / "mkdocs.yml"
    config_file.write_text(f"site_name: t\nplugins: [carve]\n{extra}", encoding="utf-8")
    config = load_config(str(config_file))
    config = config.plugins.on_config(config)
    return config.plugins.on_files(get_files(config), config=config)


FLAT = "use_directory_urls: false\n"


# --- URLs -------------------------------------------------------------------


@pytest.mark.parametrize("extra", ["", FLAT])
def test_a_url_is_quoted_as_for_a_markdown_page(tmp_path, extra):
    stems = ("a#b", "c d", "é%20")
    names = [f"guide/{stem}{ending}" for stem in stems for ending in (".crv", "Z.md")]
    files = _files(tmp_path, names, extra)
    for stem in stems:
        carve = files.get_file_from_path(f"guide/{stem}.crv")
        markdown = files.get_file_from_path(f"guide/{stem}Z.md")
        assert carve.url == markdown.url.replace("Z", "")
        assert carve.dest_uri == markdown.dest_uri.replace("Z", "")


# --- dirty builds -----------------------------------------------------------


def _build(tmp_path, settings, *arguments):
    (tmp_path / "mkdocs.yml").write_text(settings, encoding="utf-8")
    return subprocess.run(
        [sys.executable, "-m", "mkdocs", "build", *arguments],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )


@pytest.mark.parametrize("includes,rebuilt", [("true", True), ("false", False)])
def test_a_dirty_build_picks_up_a_changed_include(tmp_path, includes, rebuilt):
    docs = tmp_path / "docs"
    docs.mkdir()
    page = tmp_path / "site" / "index.html"
    settings = f"site_name: t\nplugins:\n  - carve:\n      includes: {includes}\n"
    (docs / "index.crv").write_text("{{ part.txt @code }}\n\nOLD\n", encoding="utf-8")
    (docs / "part.txt").write_text("OLD\n", encoding="utf-8")
    assert _build(tmp_path, settings).returncode == 0
    (docs / "part.txt").write_text("NEW\n", encoding="utf-8")
    os.utime(docs / "index.crv", (100, 100))
    result = _build(tmp_path, settings, "--dirty")
    assert result.returncode == 0, result.stderr
    assert ("NEW" in page.read_text(encoding="utf-8")) is rebuilt
