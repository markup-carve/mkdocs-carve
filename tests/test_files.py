"""Destinations of Carve pages: conflicts, URL quoting and dirty builds."""

from __future__ import annotations

import logging
import os
import subprocess
import sys

import pytest
from mkdocs.config import load_config
from mkdocs.exceptions import PluginError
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


@pytest.mark.parametrize(
    "names,extra,destination",
    [
        (["topic.md", "topic.crv"], "", "topic/index.html"),
        (["topic.md", "topic.crv"], FLAT, "topic.html"),
        (["index.md", "index.crv"], "", "index.html"),
        (["topic.crv", "topic/index.crv"], "", "topic/index.html"),
        (["README.crv", "README.md"], "", "index.html"),
    ],
)
def test_two_pages_for_one_destination_stop_the_build(tmp_path, names, extra, destination):
    with pytest.raises(PluginError) as caught:
        _files(tmp_path, names, extra)
    message = str(caught.value)
    assert all(f"'{name}'" in message for name in names)
    assert f"'{destination}'" in message


@pytest.mark.parametrize(
    "readme,index",
    [
        ("README.md", "index.crv"),
        ("README.crv", "index.md"),
        ("README.crv", "index.crv"),
        ("sub/README.md", "sub/index.crv"),
    ],
)
def test_an_index_wins_over_a_readme(tmp_path, caplog, readme, index):
    with caplog.at_level(logging.WARNING):
        files = _files(tmp_path, [readme, index])
    assert [f.src_uri for f in files.documentation_pages()] == [index]
    assert [r.getMessage() for r in caplog.records] == [
        f"mkdocs_carve: Excluding '{readme}' from the site because it conflicts with '{index}'."
    ]


@pytest.mark.parametrize("excluded,kept", [("topic.crv", "topic.md"), ("topic.md", "topic.crv")])
def test_an_excluded_file_is_no_conflict(tmp_path, caplog, excluded, kept):
    with caplog.at_level(logging.WARNING):
        files = _files(tmp_path, ["topic.md", "topic.crv"], f"exclude_docs: {excluded}\n")
    assert [f.src_uri for f in files.documentation_pages()] == [kept]
    assert not caplog.records


def test_separate_destinations_are_all_kept(tmp_path):
    names = ["index.crv", "topic.crv", "topic.png", "sub/README.crv", "sub/topic.md"]
    assert len(_files(tmp_path, names).src_uris) == 5


def test_a_conflict_is_named_by_a_real_build(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "topic.md").write_text("a\n", encoding="utf-8")
    (docs / "topic.crv").write_text("b\n", encoding="utf-8")
    result = _build(tmp_path, "site_name: t\nplugins: [carve]\n")
    assert result.returncode != 0
    assert (
        "carve: 'topic.crv' and 'topic.md' would both be written to 'topic/index.html'. "
        "Rename one of them, or leave it out with exclude_docs."
    ) in " ".join(result.stderr.split())
    assert "Traceback" not in result.stderr


# --- URLs -------------------------------------------------------------------


@pytest.mark.parametrize("extra", ["", FLAT])
def test_a_url_is_quoted_as_for_a_markdown_page(tmp_path, extra):
    stems = ("a#b", "c d", "é?")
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
