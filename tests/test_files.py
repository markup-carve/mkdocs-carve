"""Destinations of Carve pages: conflicts, URL quoting and dirty builds."""

from __future__ import annotations

import logging
import os
import subprocess
import sys

import pytest
from mkdocs.commands.build import build
from mkdocs.config import load_config
from mkdocs.exceptions import PluginError
from mkdocs.structure.files import File, get_files

from mkdocs_carve import plugin as plugin_module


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
        (["topic.crv", "topic/index.html"], "", "topic/index.html"),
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


def _written(files):
    return [f.src_uri for f in files if f.inclusion.is_included()]


@pytest.mark.parametrize("excluded,kept", [("topic.crv", "topic.md"), ("topic.md", "topic.crv")])
def test_an_excluded_file_is_no_conflict(tmp_path, caplog, excluded, kept):
    with caplog.at_level(logging.WARNING):
        files = _files(tmp_path, ["topic.md", "topic.crv"], f"exclude_docs: {excluded}\n")
    assert _written(files) == [kept]
    assert not caplog.records


def test_two_drafts_are_no_conflict(tmp_path):
    assert _written(_files(tmp_path, ["topic.md", "topic.crv"], "draft_docs: topic.*\n")) == []


@pytest.fixture()
def case_ignored(monkeypatch):
    """Let the file system take names that differ in case for one file."""
    monkeypatch.setattr(plugin_module, "_touch", str.lower)


@pytest.mark.parametrize(
    "names,extra",
    [
        (["Topic.crv", "topic.md"], ""),
        (["Topic.crv", "topic.md"], FLAT),
        (["Topic.md", "topic.crv"], ""),
        (["Topic.crv", "topic/index.crv"], ""),
        (["Topic.crv", "topic/index.html"], ""),
    ],
)
def test_names_that_differ_in_case_conflict_where_case_is_ignored(
    tmp_path, case_ignored, names, extra
):
    with pytest.raises(PluginError, match="would both be written to") as caught:
        _files(tmp_path, names, extra)
    assert all(f"'{name}'" in str(caught.value) for name in names)


def test_names_that_differ_in_case_are_kept_where_case_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(plugin_module, "_touch", str)
    assert len(_written(_files(tmp_path, ["Topic.crv", "topic.md"]))) == 2


@pytest.mark.parametrize(
    "names",
    [
        ["Topic/index.html", "topic/index.html"],
        ["\u0130.html", "i\u0307.html"],
        ["\u03c3.html", "\u03c2.html"],
        ["\u00e9.html", "e\u0301.html"],
    ],
)
def test_the_file_system_decides_which_names_are_one_file(tmp_path, names):
    first, second = (tmp_path / "own" / name for name in names)
    first.parent.mkdir(parents=True)
    first.touch()
    one_file = second.exists()
    written = plugin_module._written_files(names, str(tmp_path / "site" / "missing"))
    assert (len(set(written.values())) == 1) is one_file
    assert [p.name for p in tmp_path.iterdir()] == ["own"]


def test_the_probe_stays_short_and_in_its_folder(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(plugin_module, "_touch", lambda path: seen.append(path))
    plugin_module._written_files([f"../{'a' * 200}/T/b.html", f"../{'a' * 200}/t/b.html"], str(tmp_path))
    assert [os.path.relpath(path, tmp_path).split(os.sep)[1:] for path in seen] == [["T"], ["t"]]


def test_an_excluded_page_does_not_stop_files_it_has_no_part_in(tmp_path):
    names = ["topic.md", "topic/index.html", "topic.crv"]
    files = _files(tmp_path, names, "exclude_docs: topic.crv\n")
    assert "topic.crv" not in _written(files)


def test_names_are_compared_as_written_where_nothing_can_be_created(tmp_path, monkeypatch):
    def refuse(path):
        raise PermissionError(path)

    monkeypatch.setattr(plugin_module, "_touch", refuse)
    assert plugin_module._written_files(["A", "a"], str(tmp_path)) == {"A": "A", "a": "a"}


def _preview(tmp_path, names, drafts, command="serve"):
    """Run the build of `mkdocs serve`, and return the site directory."""
    for name in names:
        path = tmp_path / "docs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"from {name}\n", encoding="utf-8")
    (tmp_path / "mkdocs.yml").write_text(
        f"site_name: t\nplugins: [carve]\ndraft_docs: {drafts}\n", encoding="utf-8"
    )
    config = load_config(str(tmp_path / "mkdocs.yml"))
    config.plugins.on_startup(command=command, dirty=False)
    build(config, serve_url="http://localhost/" if command == "serve" else None)
    return tmp_path / "site"


def _warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


@pytest.mark.parametrize(
    "names,drafts,destination",
    [
        (["topic.md", "topic.crv"], "topic.md", "topic/index.html"),
        (["topic.md", "topic.crv"], "topic.crv", "topic/index.html"),
        (["topic.md", "topic.crv"], "topic.*", "topic/index.html"),
        (["README.crv", "index.crv"], "index.crv", "index.html"),
        (["topic.crv", "topic/index.html"], "topic.crv", "topic/index.html"),
    ],
)
def test_a_preview_names_the_page_a_draft_conflicts_with(
    tmp_path, caplog, names, drafts, destination
):
    site = _preview(tmp_path, names, drafts)
    (message,) = _warnings(caplog)
    assert all(f"'{name}'" in message for name in names)
    assert f"are written to '{destination}' in this preview" in message
    assert (site / destination).is_file()


def test_a_preview_without_drafts_does_not_warn(tmp_path, caplog):
    # `mkdocs serve --clean` announces itself as a build.
    site = _preview(tmp_path, ["topic.md", "topic.crv"], "topic.md", command="build")
    assert not _warnings(caplog)
    assert "from topic.crv" in (site / "topic/index.html").read_text(encoding="utf-8")


def test_a_readme_left_out_of_a_preview_is_named_once(tmp_path, caplog):
    _preview(tmp_path, ["README.crv", "index.crv"], "none")
    assert _warnings(caplog) == [
        "mkdocs_carve: Excluding 'README.crv' from the site because it conflicts with 'index.crv'."
    ]


def test_a_link_to_an_excluded_page_still_reaches_the_one_that_is_built(tmp_path):
    (tmp_path / "docs").mkdir()
    for name, text in (("topic.md", "a"), ("topic.crv", "b"), ("index.md", "[Topic](topic.md)")):
        (tmp_path / "docs" / name).write_text(text + "\n", encoding="utf-8")
    result = _build(tmp_path, "site_name: t\nplugins: [carve]\nexclude_docs: topic.md\n")
    assert result.returncode == 0, result.stderr
    assert 'href="topic/"' in (tmp_path / "site" / "index.html").read_text(encoding="utf-8")


def test_a_generated_page_can_be_excluded(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "topic.crv").write_text("x\n", encoding="utf-8")
    (tmp_path / "mkdocs.yml").write_text(
        "site_name: t\nplugins: [carve]\nexclude_docs: topic.md\n", encoding="utf-8"
    )
    config = load_config(str(tmp_path / "mkdocs.yml"))
    config = config.plugins.on_config(config)
    files = get_files(config)
    files.append(File.generated(config, "topic.md", content="generated"))
    assert _written(config.plugins.on_files(files, config=config)) == ["topic.crv"]


@pytest.mark.parametrize(
    "names,excluded,kept",
    [
        (["topic.md", "topic/README.md", "topic/index.crv"], "/topic.md", "topic/index.crv"),
        (["README.crv", "README.md", "index.crv"], "none", "index.crv"),
    ],
)
def test_all_pages_of_a_destination_are_settled_together(tmp_path, names, excluded, kept):
    assert _written(_files(tmp_path, names, f"exclude_docs: {excluded}\n")) == [kept]


def test_a_page_from_a_later_hook_is_checked(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "topic.crv").write_text("x\n", encoding="utf-8")
    (tmp_path / "hook.py").write_text(
        "from mkdocs.plugins import event_priority\n"
        "from mkdocs.structure.files import File\n\n\n"
        "@event_priority(-100)\n"
        "def on_files(files, config):\n"
        "    files.append(File.generated(config, 'topic.md', content='x'))\n",
        encoding="utf-8",
    )
    result = _build(tmp_path, "site_name: t\nplugins: [carve]\nhooks: [hook.py]\n")
    assert result.returncode != 0
    assert "would both be written to" in " ".join(result.stderr.split())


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
    # The old time stamp hides this edit, so it shows whether the page was rendered.
    (docs / "index.crv").write_text("{{ part.txt @code }}\n\nEDITED\n", encoding="utf-8")
    os.utime(docs / "index.crv", (100, 100))
    result = _build(tmp_path, settings, "--dirty")
    assert result.returncode == 0, result.stderr
    text = page.read_text(encoding="utf-8")
    assert ("NEW" in text) is rebuilt
    assert ("EDITED" in text) is rebuilt
