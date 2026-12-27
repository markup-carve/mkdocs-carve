"""Source-relative links and images on a Carve page, resolved as on a Markdown page."""

from __future__ import annotations

import subprocess
import sys

import pytest
from mkdocs.config import load_config
from mkdocs.structure.files import get_files
from mkdocs.structure.pages import Page

SETTINGS = "      extensions: []\n"


def _render(tmp_path, source, settings=SETTINGS, directory_urls=True, name="guide/intro.crv"):
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    for other in ("about.crv", "markdown-page.md", "a b&c.crv", "guide/logo.png"):
        (docs / other).write_text("x\n", encoding="utf-8")
    (docs / name).write_text(source, encoding="utf-8")
    config_file = tmp_path / "mkdocs.yml"
    config_file.write_text(
        f"site_name: t\nuse_directory_urls: {str(directory_urls).lower()}\n"
        f"plugins:\n  - carve:\n{settings}",
        encoding="utf-8",
    )
    config = load_config(str(config_file))
    config = config.plugins.on_config(config)
    files = config.plugins.on_files(get_files(config), config=config)
    page = Page(None, files.get_file_from_path(name), config)
    page.read_source(config)
    page.markdown = config.plugins.on_page_markdown(
        page.markdown, page=page, config=config, files=files
    )
    page.render(config, files)
    return page


SOURCE = "[About](../about.crv#About) [More](../markdown-page.md) ![Logo](logo.png)\n"


@pytest.mark.parametrize(
    "directory_urls,expected",
    [
        (True, ["../../about/#About", "../../markdown-page/", "../logo.png"]),
        (False, ["../about.html#About", "../markdown-page.html", "logo.png"]),
    ],
)
def test_links_and_images_point_at_the_built_files(tmp_path, directory_urls, expected):
    about, more, logo = expected
    assert _render(tmp_path, SOURCE, directory_urls=directory_urls).content == (
        f'<p><a href="{about}">About</a> <a href="{more}">More</a> '
        f'<img src="{logo}" alt="Logo"></p>'
    )


def test_a_carve_page_and_a_markdown_page_agree(tmp_path):
    for kind in ("crv", "md"):
        (tmp_path / kind).mkdir()
    carve = _render(tmp_path / "crv", SOURCE)
    markdown = _render(tmp_path / "md", SOURCE, name="guide/intro.md")
    # Python-Markdown closes an image with ` />` and puts `alt` first.
    for url in ("../../about/#About", "../../markdown-page/", "../logo.png"):
        assert f'="{url}"' in carve.content
        assert f'="{url}"' in markdown.content


@pytest.mark.parametrize(
    "source",
    [
        "[x](https://example.com/about.crv)\n",
        "[x](//example.com/a.md)\n",
        "[x](mailto:a@example.com)\n",
        "[x](/about.crv)\n",
        "[x](#Part)\n\n== Part\n",
        "[x](http://[x)\n",
        "`[x](../about.crv)`\n",
    ],
)
def test_other_urls_are_left_alone(tmp_path, source):
    from mkdocs_carve.plugin import convert_carve

    assert _render(tmp_path, source).content == convert_carve(source).rstrip("\n")


def test_every_link_on_the_page_is_resolved(tmp_path):
    source = (
        "= [H](../about.crv)\n\n[ref][r] and[^1]\n\n[![n](logo.png)](../about.crv?q=1&r=2)\n\n"
        "[r]: ../about.crv\n[^1]: [f](../a%20b&c.crv)\n"
    )
    content = _render(tmp_path, source).content
    assert ".crv" not in content
    assert content.count('href="../../about/"') == 2
    assert '<a href="../../about/?q=1&amp;r=2"><img src="../logo.png" alt="n"></a>' in content
    assert 'href="../../a b&amp;c/"' in content or 'href="../../a%20b%26c/"' in content


def test_raw_html_and_wiki_links_are_left_alone(tmp_path):
    settings = "      raw_html: true\n      extensions: [wikilinks]\n"
    source = '```=html\n<a href="../about.crv">x</a>\n```\n\n:wiki[Foo Bar]\n'
    content = _render(tmp_path, source, settings=settings).content
    assert '<a href="../about.crv">x</a>' in content
    assert 'href="foo-bar"' in content


@pytest.mark.parametrize(
    "tag",
    [
        """<a title='try href="../about.crv" here' href="../about.crv">""",
        """<a title='<img src="logo.png">' href='../about.crv'>""",
        """<a href="../about.crv" title='raw'>""",
        '<A href="../about.crv">',
    ],
)
def test_raw_html_in_another_notation_is_never_changed(tmp_path, tag):
    source = f"[a](../about.crv)\n\n```=html\n{tag}x</a>\n```\n"
    assert tag in _render(tmp_path, source, settings="      raw_html: true\n").content


def test_only_the_attribute_of_the_element_is_rewritten(tmp_path):
    source = '[a](../about.crv){src="../about.crv" title="href=\\"x\\""}\n'
    content = _render(tmp_path, source).content
    assert 'href="../../about/"' in content
    assert 'src="../about.crv"' in content
    assert 'title="href=&quot;x&quot;"' in content


def test_a_link_to_a_name_with_reserved_characters_is_quoted(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a#b%20c.crv").write_text("x\n", encoding="utf-8")
    content = _render(tmp_path, "[x](../a%23b%2520c.crv#y)\n").content
    assert 'href="../../a%23b%2520c/#y"' in content


def test_an_included_link_resolves_from_the_page(tmp_path):
    (tmp_path / "frag.crv").write_text("[A](../about.crv)\n", encoding="utf-8")
    settings = SETTINGS + f"      includes: true\n      include_root: {tmp_path}\n"
    page = _render(tmp_path, "{{ ../../frag.crv }}\n", settings=settings)
    assert '<a href="../../about/">A</a>' in page.content


@pytest.mark.parametrize("command", [["build"], ["build", "--strict"]])
def test_a_missing_target_is_reported_without_failing_a_strict_build(tmp_path, command):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.crv").write_text("[x](gone.crv) [y](#gone)\n", encoding="utf-8")
    (tmp_path / "mkdocs.yml").write_text(
        "site_name: t\nplugins: [carve]\nvalidation: {links: {not_found: warn, anchors: warn}}\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "mkdocs", *command], capture_output=True, text=True, cwd=tmp_path
    )
    assert result.returncode == 0, result.stderr
    assert "INFO    -  Doc file 'index.crv' contains a link 'gone.crv'" in result.stderr


def test_absolute_links_can_be_relative_to_the_docs(tmp_path):
    settings = SETTINGS + "validation: {links: {absolute_links: relative_to_docs}}\n"
    assert 'href="../../about/"' in _render(tmp_path, "[a](/about.crv)\n", settings=settings).content
