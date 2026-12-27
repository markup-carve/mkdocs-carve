"""Where a lint finding is reported, and how many include warnings were dropped."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from mkdocs.config.base import ValidationError

from mkdocs_carve import plugin as plugin_module
from mkdocs_carve.plugin import CarvePlugin


def _warnings(tmp_path, caplog, source, **options):
    plugin = CarvePlugin()
    errors, warnings = plugin.load_config({"includes": True, **options})
    assert not errors and not warnings, (errors, warnings)
    plugin.on_config({"docs_dir": str(tmp_path)})
    file = SimpleNamespace(src_uri="index.crv", abs_src_path=str(tmp_path / "index.crv"))
    with caplog.at_level(logging.WARNING):
        plugin.on_page_markdown(
            source, page=SimpleNamespace(file=file), config={}, files=None
        )
    return [r.getMessage() for r in caplog.records]


# --- positions in an included file ------------------------------------------


@pytest.mark.parametrize(
    "data,where",
    [
        ("é🙂\r\n\r\n{.red}\r\n".encode(), "3:1"),
        (b"\xef\xbb\xbf{.red}\n", "1:1"),
        (b"\xef\xbb\xbfa\r\n\r\n{.red}\n", "3:1"),
        ("é\n\n- 🙂\n\n  {.red}\n".encode(), "5:3"),
    ],
)
def test_a_position_counts_the_bytes_of_the_included_file(tmp_path, caplog, data, where):
    (tmp_path / "part.crv").write_bytes(data)
    messages = _warnings(tmp_path, caplog, "{{ part.crv }}\n", lint=True)
    assert len(messages) == 1
    assert f"index.crv: part.crv:{where}: unattached-block-attribute: " in messages[0]


def test_an_included_file_is_read_once_per_lint_pass(tmp_path, caplog, monkeypatch):
    (tmp_path / "part.crv").write_text("a\n\n{.red}\n\n" * 20, encoding="utf-8")
    opened = []
    read = plugin_module.CarvePlugin._included_bytes
    monkeypatch.setattr(
        plugin_module.CarvePlugin,
        "_included_bytes",
        lambda self, origin: opened.append(origin) or read(self, origin),
    )
    messages = _warnings(tmp_path, caplog, "{.x}\n\n{{ part.crv }}\n\n{.y}\n", lint=True)
    assert len(messages) > 20
    assert opened == ["part.crv"]


# --- the suppressed count ---------------------------------------------------


def test_render_losses_are_not_counted_as_include_warnings(tmp_path, caplog):
    assert _warnings(tmp_path, caplog, "`hi`{=latex}\n\n" * 101) == []


def test_only_dropped_include_warnings_are_counted(tmp_path, caplog):
    messages = _warnings(tmp_path, caplog, "{{ missing.crv }}\n\n" * 101)
    assert len(messages) == 101
    assert messages[-1] == "mkdocs_carve: index.crv: 1 further include warnings suppressed"


def test_the_count_holds_with_extension_options(tmp_path, caplog):
    messages = _warnings(
        tmp_path,
        caplog,
        "{{ missing.crv }}\n\n" * 101,
        extensions=[{"heading_permalinks": {"symbol": "#"}}],
    )
    assert "1 further include warnings suppressed" in messages[-1]


# --- the include root -------------------------------------------------------


@pytest.mark.parametrize("root", ["", ".", "docs"])
def test_an_explicit_root_that_is_not_absolute_is_refused(tmp_path, root):
    with pytest.raises(ValidationError, match="include_root: "):
        _warnings(tmp_path, SimpleNamespace(), "", include_root=root)
