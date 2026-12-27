"""What MkDocs makes of a Carve page: source, content, title and contents table."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from mkdocs.config import load_config
from mkdocs.structure.files import get_files
from mkdocs.structure.pages import Page

from mkdocs_carve.page import read_source
from mkdocs_carve.plugin import CarvePlugin, convert_carve

CORE = "      extensions: []\n"


def _page(tmp_path, source, name="my-file.crv", options=CORE, extra="", edit=None):
    """Take one page through the steps `mkdocs build` runs up to the template."""
    docs = tmp_path / "docs"
    docs.mkdir()
    data = source if isinstance(source, bytes) else source.encode("utf-8")
    (docs / name).write_bytes(data)
    config_file = tmp_path / "mkdocs.yml"
    config_file.write_text(
        f"site_name: t\n{extra}plugins:\n  - carve:\n{options}", encoding="utf-8"
    )
    config = load_config(str(config_file))
    config = config.plugins.on_config(config)
    files = config.plugins.on_files(get_files(config), config=config)
    page = Page(None, files.get_file_from_path(name), config)
    page = config.plugins.on_pre_page(page, config=config, files=files)
    page.read_source(config)
    markdown = edit(page.markdown) if edit else page.markdown
    page.markdown = config.plugins.on_page_markdown(
        markdown, page=page, config=config, files=files
    )
    page.render(config, files)
    return page


# --- the source reaches the engine whole -----------------------------------


@pytest.mark.parametrize(
    "source",
    [
        "Note: keep me\n\nBody\n",
        "12:30 train\n",
        "https://example.com\n",
        "std::vector\n",
        "title: X\nauthor: Y\n\nBody\n",
        "\n---\n\nBody\n",
        "---\ntitle: T\n---\n\n---\n\nBody\n",
        "---\n- not a mapping\n---\n\nBody\n",
    ],
)
def test_no_leading_line_is_lost(tmp_path, source):
    page = _page(tmp_path, source)
    assert page.content.strip()
    assert page.content == convert_carve(source)


def test_a_key_value_paragraph_is_not_page_metadata(tmp_path):
    page = _page(tmp_path, "title: X\n\nBody\n")
    assert page.meta == {}
    assert page.title == "My file"


def test_yaml_frontmatter_stays_page_metadata(tmp_path):
    page = _page(tmp_path, b"\xef\xbb\xbf---\r\ntitle: T\r\n---\r\n\r\nBody\r\n")
    assert page.meta == {"title": "T"}
    assert page.title == "T"
    assert page.content == "<p>Body</p>"


def test_yaml_frontmatter_closed_with_dots_keeps_the_page(tmp_path):
    page = _page(tmp_path, "---\ntitle: T\n...\n\nBody\n")
    assert page.meta == {"title": "T"}
    assert page.content == "<p>Body</p>"


def test_an_edit_by_an_earlier_plugin_survives(tmp_path):
    page = _page(tmp_path, "Note: keep\n\nBody\n", edit=lambda text: text + "\nAdded\n")
    assert page.content == "<p>Note: keep</p>\n<p>Body</p>\n<p>Added</p>"


def test_a_lint_finding_counts_the_frontmatter_lines(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        _page(tmp_path, "---\ntitle: T\n---\n\n{.red}\n", options="      lint: true\n")
    messages = [r.getMessage() for r in caplog.records]
    assert any("my-file.crv:5:1: unattached-block-attribute" in m for m in messages), messages


def test_a_leading_blank_line_is_no_frontmatter_finding(tmp_path, caplog):
    with caplog.at_level(logging.WARNING):
        _page(tmp_path, "\n---\n\nBody\n", options="      lint: true\n")
    assert not [r.getMessage() for r in caplog.records]


# --- the engine's HTML reaches the theme unchanged --------------------------


@pytest.mark.parametrize(
    "source",
    [
        "````md\nStart\n```py\nx < 2\n```\nend\n````\n",
        "```sh\nmake:\n\techo ok\n   \n```\n",
        "![*a* `c`](/i.png)\n",
    ],
)
def test_markdown_syntax_in_the_html_is_left_alone(tmp_path, source):
    assert _page(tmp_path, source).content == convert_carve(source)


# --- title, contents table and anchors --------------------------------------

HEADINGS = "= Top & *more*\n\n== Part `x<y`\n\n=== Deep\n\n== Last\n"


def _outline(items):
    return [(i.title, i.id, i.level, _outline(i.children)) for i in items]


def test_title_and_toc_follow_the_headings(tmp_path):
    page = _page(tmp_path, HEADINGS, options="      lint: false\n")
    assert page.title == "Top &amp; more"
    assert _outline(page.toc) == [
        (
            "Top &amp; more",
            "Top-more",
            1,
            [
                ("Part x&lt;y", "Part-x-y", 2, [("Deep", "Deep", 3, [])]),
                ("Last", "Last", 2, []),
            ],
        )
    ]
    assert {"Top-more", "Part-x-y", "Deep", "Last"} <= page.present_anchor_ids


def test_a_homepage_takes_its_heading_as_title(tmp_path):
    assert _page(tmp_path, "= Welcome\n", name="index.crv").title == "Welcome"


def test_a_shifted_heading_is_still_the_title(tmp_path):
    page = _page(tmp_path, "= Welcome\n\n== Part\n", options=CORE + "      heading_shift: 1\n")
    assert "<h2>Welcome</h2>" in page.content
    assert page.title == "Welcome"


@pytest.mark.parametrize("css_class", ["contents", "''"])
def test_a_contents_table_with_its_own_class_does_not_hide_the_title(tmp_path, css_class):
    options = f"      extensions: [{{table_of_contents: {{css_class: {css_class}}}}}]\n"
    assert _page(tmp_path, "= Welcome\n", options=options).title == "Welcome"


def test_an_authored_link_to_the_heading_itself_is_part_of_its_name(tmp_path):
    options = "      extensions: [heading_permalinks]\n"
    page = _page(tmp_path, "= [Home](#Home)\n", options=options)
    assert page.title == "Home"
    assert [item.title for item in page.toc] == ["Home"]


def test_a_heading_after_text_is_not_the_title(tmp_path):
    page = _page(tmp_path, "Intro\n\n= Later\n")
    assert page.title == "My file"
    assert [item.title for item in page.toc] == ["Later"]


def test_a_frontmatter_title_wins_over_the_heading(tmp_path):
    assert _page(tmp_path, "---\ntitle: T\n---\n\n= Top\n").title == "T"


def test_generated_heading_parts_stay_out_of_the_names(tmp_path):
    options = (
        "      extensions: [heading_permalinks, heading_numbers, table_of_contents]\n"
        "      symbols: {pic: '<img alt=\"P\" src=\"/p.svg\">'}\n"
    )
    page = _page(tmp_path, "= Top ![Logo](/l.png)[^1] :pic:\n\n[^1]: n\n", options=options)
    assert page.title == "Top Logo P"
    assert [item.title for item in page.toc] == ["Top Logo P"]


def test_a_raw_html_heading_stays_out_of_the_toc(tmp_path):
    source = '= Top\n\n```=html\n<h2 id="raw">Raw</h2>\n```\n\n> == Quoted\n'
    page = _page(tmp_path, source, options=CORE + "      raw_html: true\n")
    assert [item.id for item in page.toc.items[0].children] == ["Quoted"]
    assert "raw" in page.present_anchor_ids


def test_toc_uses_an_included_heading(tmp_path):
    (tmp_path / "frag.crv").write_text("== Child\n", encoding="utf-8")
    options = CORE + f"      includes: true\n      include_root: {tmp_path}\n"
    page = _page(tmp_path, "= Top\n\n{{ ../frag.crv }}\n", options=options)
    assert [item.id for item in page.toc.items[0].children] == ["Child"]


@pytest.mark.parametrize("depth,ids", [("1", ["Top-more"]), ("2-2", ["Part-x-y", "Last"])])
def test_the_toc_depth_of_the_site_applies(tmp_path, depth, ids):
    extra = f"markdown_extensions:\n  - toc:\n      toc_depth: {depth}\n"
    page = _page(tmp_path, HEADINGS, extra=extra)
    assert [item.id for item in page.toc] == ids
    assert not any(item.children for item in page.toc)


def test_a_markdown_page_keeps_the_mkdocs_render(tmp_path):
    page = _page(tmp_path, "Note: meta\n\n# Top\n\n![a](x)\n", name="page.md")
    assert page.meta == {"note": "meta"}
    assert "render" not in vars(page)
    assert page.title == "Top"


@pytest.mark.parametrize("on_disk", [{"content_string": "Note: x\n"}, {}])
def test_a_source_from_another_plugin_is_used_as_given(tmp_path, on_disk):
    plugin = CarvePlugin()
    plugin.load_config({"extensions": []})
    missing = str(tmp_path / "missing.crv")
    file = SimpleNamespace(src_uri="p.crv", abs_src_path=missing, **on_disk)
    page = SimpleNamespace(file=file, markdown="Other", meta={})
    assert plugin.on_page_markdown("Other", page=page, config={}, files=None) == "<p>Other</p>"


def test_a_read_hook_that_returns_nothing_changes_nothing(tmp_path):
    (tmp_path / "hook.py").write_text(
        "def on_page_read_source(page, config):\n    return None\n", encoding="utf-8"
    )
    page = _page(tmp_path, "title: Keep\n\nBody\n", extra="hooks: [hook.py]\n")
    assert page.content == "<p>title: Keep</p>\n<p>Body</p>"
    assert page.title == "My file"


def test_a_page_is_read_from_disk_where_the_file_has_no_text_of_its_own(tmp_path):
    source = tmp_path / "p.crv"
    source.write_bytes(b"\xef\xbb\xbf---\r\ntitle: T\r\n---\r\nNote: x\r\n")
    page = SimpleNamespace(file=SimpleNamespace(abs_src_path=str(source)))
    hooks = SimpleNamespace(on_page_read_source=lambda **_: None)
    read_source(page, SimpleNamespace(plugins=hooks))
    assert (page.markdown, page.meta) == ("Note: x\n", {"title": "T"})


def test_a_plugin_may_change_the_metadata(tmp_path):
    (tmp_path / "hook.py").write_text(
        "def on_page_markdown(markdown, page, config, files):\n    page.meta['title'] = 'Set'\n",
        encoding="utf-8",
    )
    page = _page(tmp_path, "title: Keep\n\nBody\n", extra="hooks: [hook.py]\n")
    assert page.content == "<p>title: Keep</p>\n<p>Body</p>"
    assert page.title == "Set"


@pytest.mark.parametrize(
    "hook,expected",
    [
        ("    return Page(None, page.file, config)\n", "<p>title: Keep</p>\n<p>Body</p>"),
        ("    page.read_source = lambda config: vars(page).update(markdown='Mine')\n", "<p>Mine</p>"),
    ],
)
def test_a_page_another_plugin_prepared(tmp_path, hook, expected):
    (tmp_path / "hook.py").write_text(
        f"from mkdocs.structure.pages import Page\n\n\ndef on_pre_page(page, config, files):\n{hook}",
        encoding="utf-8",
    )
    page = _page(tmp_path, "title: Keep\n\nBody\n", extra="hooks: [hook.py]\n")
    assert page.content == expected


def test_front_matter_from_a_read_hook_is_metadata(tmp_path):
    (tmp_path / "hook.py").write_text(
        "def on_page_read_source(page, config):\n    return '---\\ntitle: Hello\\n---\\nBody\\n'\n",
        encoding="utf-8",
    )
    page = _page(tmp_path, "title: Hello\n\nBody\n", extra="hooks: [hook.py]\n")
    assert page.content == "<p>Body</p>"
    assert page.title == "Hello"


def test_an_authored_navigation_counts_as_text_before_the_heading(tmp_path):
    source = '```=html\n<nav><a href="/">Start</a></nav>\n```\n\n= Later\n'
    assert _page(tmp_path, source, options=CORE + "      raw_html: true\n").title == "My file"


def test_lines_another_plugin_removed_from_the_source_stay_removed(tmp_path):
    (tmp_path / "hook.py").write_text(
        "def on_page_read_source(page, config):\n    return 'Body\\n'\n", encoding="utf-8"
    )
    page = _page(tmp_path, "Note: original\n\nBody\n", extra="hooks: [hook.py]\n")
    assert page.content == "<p>Body</p>"
