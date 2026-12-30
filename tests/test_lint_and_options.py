"""The `lint` switch and per-extension options in `extensions`."""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest
from mkdocs.config.base import ValidationError

from mkdocs_carve import plugin as plugin_module
from mkdocs_carve.plugin import (
    PARSE_FINDINGS,
    CarvePlugin,
    convert_carve_with_includes,
    split_extensions,
)

UNATTACHED = "para\n\n{#id .cls}\n"

LINT_SHAPE_GAP = (
    "0.1 carve.lint(source, extensions=) call shape; 0.2 reads extensions from the "
    "options (test_lint_receives_the_engine_extensions)"
)


def _plugin(**options):
    plugin = CarvePlugin()
    errors, warnings = plugin.load_config(options)
    assert not errors and not warnings, (errors, warnings)
    plugin.on_config({"docs_dir": os.getcwd()})
    return plugin


def _render(plugin, source, src_uri="page.crv"):
    page = SimpleNamespace(file=SimpleNamespace(src_uri=src_uri, abs_src_path=None))
    return plugin.on_page_markdown(source, page=page, config={}, files=None)


# --- lint ------------------------------------------------------------------


def test_lint_is_off_by_default(caplog):
    with caplog.at_level(logging.WARNING):
        _render(_plugin(), UNATTACHED)
    assert not [r for r in caplog.records if "unattached-block-attribute" in r.getMessage()]


def test_a_lint_finding_is_a_warning_located_on_the_page(caplog):
    with caplog.at_level(logging.WARNING):
        _render(_plugin(lint=True), UNATTACHED, "guide/intro.crv")
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert any(
        "guide/intro.crv:3:1: unattached-block-attribute: " in m for m in messages
    ), messages


def test_a_clean_page_logs_nothing(caplog):
    with caplog.at_level(logging.WARNING):
        _render(_plugin(lint=True), "# Title\n\nClean text.\n")
    assert not caplog.records


def test_lint_never_touches_markdown_pages(caplog):
    with caplog.at_level(logging.WARNING):
        out = _render(_plugin(lint=True), UNATTACHED, "page.md")
    assert out == UNATTACHED
    assert not caplog.records


def test_lint_reads_the_configured_extensions(monkeypatch):
    pytest.skip(LINT_SHAPE_GAP)
    import carve

    seen = []
    real = carve.lint

    def spy(source, extensions=None):
        seen.append(extensions)
        return real(source, extensions=extensions)

    monkeypatch.setattr(carve, "lint", spy)
    _render(_plugin(lint=True, extensions=["wikilinks"]), "text\n")
    assert seen == [["wikilinks"]]


def _build(tmp_path, lint, strict):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.crv").write_text(UNATTACHED, encoding="utf-8")
    cfg = tmp_path / "mkdocs.yml"
    cfg.write_text(
        "site_name: t\nplugins:\n  - carve:\n      lint: %s\n" % ("true" if lint else "false"),
        encoding="utf-8",
    )
    args = [sys.executable, "-m", "mkdocs", "build", "-f", str(cfg), "--site-dir", str(tmp_path / "site")]
    if strict:
        args.append("--strict")
    return subprocess.run(args, capture_output=True, text=True, cwd=tmp_path)


def test_strict_build_fails_on_a_lint_finding(tmp_path):
    result = _build(tmp_path, lint=True, strict=True)
    assert result.returncode != 0
    assert "unattached-block-attribute" in result.stderr


def test_non_strict_build_warns_and_succeeds(tmp_path):
    result = _build(tmp_path, lint=True, strict=False)
    assert result.returncode == 0, result.stderr
    assert "unattached-block-attribute" in result.stderr


def test_strict_build_without_lint_is_unaffected(tmp_path):
    result = _build(tmp_path, lint=False, strict=True)
    assert result.returncode == 0, result.stderr


# --- extension options -----------------------------------------------------


def test_split_keeps_plain_names_and_collects_options():
    names, options = split_extensions(
        ["math_block", {"wikilinks": {"css_class": "wl"}}, {"list_table": None}]
    )
    assert names == ["math_block", "wikilinks", "list_table"]
    assert options == {"wikilinks": {"css_class": "wl"}}


def test_split_without_options_passes_none():
    assert split_extensions(["a", "b"]) == (["a", "b"], None)


@pytest.mark.parametrize(
    "entry",
    [{"a": {}, "b": {}}, {"wikilinks": "wl"}, {"wikilinks": ["css_class"]}],
)
def test_a_malformed_entry_is_a_configuration_error(entry):
    with pytest.raises(ValidationError):
        split_extensions([entry])


def test_wikilink_options_reach_the_engine():
    plugin = _plugin(
        extensions=[{"wikilinks": {"css_class": "wl", "new_window": True}}]
    )
    out = _render(plugin, ":wiki[Foo Bar]\n")
    assert 'class="wl"' in out
    assert 'target="_blank"' in out


def test_options_on_the_default_extension_change_its_output():
    plugin = _plugin(extensions=[{"heading_permalinks": {"symbol": "#"}}])
    out = _render(plugin, "# Hi\n")
    assert ">#</a>" in out
    assert "¶" not in out


def test_an_unknown_option_is_refused_before_any_page():
    plugin = CarvePlugin()
    plugin.load_config({"extensions": [{"wikilinks": {"url_template": "/w/{}"}}]})
    with pytest.raises(ValidationError, match="url_template"):
        plugin.on_config({"docs_dir": os.getcwd()})


@pytest.mark.parametrize("key", [1, "bad_[", "bad_\\"])
def test_a_malformed_option_key_stays_a_configuration_error(key):
    plugin = CarvePlugin()
    plugin.load_config({"extensions": [{"wikilinks": {key: True}}]})
    with pytest.raises(ValidationError):
        plugin.on_config({"docs_dir": os.getcwd()})


def test_an_unknown_extension_name_is_refused_before_any_page():
    plugin = CarvePlugin()
    plugin.load_config({"extensions": ["no_such_extension"]})
    with pytest.raises(ValidationError, match="no_such_extension"):
        plugin.on_config({"docs_dir": os.getcwd()})


@pytest.mark.parametrize(
    "setting,message",
    [
        ("extensions: [no_such_extension]", "no_such_extension"),
        ("extensions: [heading-level-shift]", "heading_shift: 1"),
        ("extensions: [{a: 1}]", "options must be a mapping"),
        ("symbols: gone.json", "gone.json"),
        ("{includes: true, include_root: relative}", "include_root"),
    ],
)
def test_a_refused_setting_ends_the_build_without_a_traceback(tmp_path, setting, message):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "index.crv").write_text("x\n", encoding="utf-8")
    config = setting if setting.startswith("{") else f"{{{setting}}}"
    (tmp_path / "mkdocs.yml").write_text(
        f"site_name: t\nplugins:\n  - carve: {config}\n", encoding="utf-8"
    )
    result = subprocess.run(
        [sys.executable, "-m", "mkdocs", "build"], capture_output=True, text=True, cwd=tmp_path
    )
    assert result.returncode == 1
    assert message in result.stderr
    assert "Traceback" not in result.stderr


def test_options_reach_the_engine_on_the_include_path(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "frag.crv").write_text(":wiki[Foo Bar]\n", encoding="utf-8")
    page_path = docs / "page.crv"
    page_path.write_text("{{ frag.crv }}\n", encoding="utf-8")
    plugin = CarvePlugin()
    plugin.load_config(
        {"includes": True, "extensions": [{"wikilinks": {"css_class": "wl"}}]}
    )
    plugin.on_config({"docs_dir": str(docs)})
    page = SimpleNamespace(
        file=SimpleNamespace(src_uri="page.crv", abs_src_path=str(page_path))
    )
    out = plugin.on_page_markdown(
        page_path.read_text(encoding="utf-8"), page=page, config={}, files=None
    )
    assert 'class="wl"' in out


def test_an_option_of_the_wrong_type_names_the_option_not_the_engine():
    plugin = CarvePlugin()
    plugin.load_config({"extensions": [{"wikilinks": {"new_window": "false"}}]})
    with pytest.raises(ValidationError) as caught:
        plugin.on_config({"docs_dir": os.getcwd()})
    assert "new_window" in str(caught.value)
    assert "upgrade" not in str(caught.value)


# --- lint across includes --------------------------------------------------


def _include_site(tmp_path, includes=True):
    docs = tmp_path / "docs"
    (docs / "parts").mkdir(parents=True)
    (docs / "parts" / "frag.crv").write_text(UNATTACHED, encoding="utf-8")
    page_path = docs / "page.crv"
    page_path.write_text("Intro.\n\n{{ parts/frag.crv }}\n\n{{ missing.crv }}\n", encoding="utf-8")
    plugin = CarvePlugin()
    plugin.load_config({"lint": True, "includes": includes})
    plugin.on_config({"docs_dir": str(docs)})
    page = SimpleNamespace(file=SimpleNamespace(src_uri="page.crv", abs_src_path=str(page_path)))
    return plugin, page, page_path.read_text(encoding="utf-8")


def test_a_finding_inside_an_included_file_names_the_file_and_the_site(tmp_path, caplog):
    plugin, page, source = _include_site(tmp_path)
    with caplog.at_level(logging.WARNING):
        plugin.on_page_markdown(source, page=page, config={}, files=None)
    messages = [r.getMessage() for r in caplog.records]
    # The 0.2 diagnostic carries no include chain, so the 0.1
    # "(included at page.crv:3:1)" suffix is gone.
    assert any(
        "page.crv: parts/frag.crv:3:1: unattached-block-attribute: " in m
        for m in messages
    ), messages


def test_an_unresolved_include_is_warned_once_not_twice(tmp_path, caplog):
    plugin, page, source = _include_site(tmp_path)
    with caplog.at_level(logging.WARNING):
        plugin.on_page_markdown(source, page=page, config={}, files=None)
    # C2-N-061: 0.2 reports the cause, include-not-found, not include-unresolved.
    unresolved = [r for r in caplog.records if "include-not-found" in r.getMessage()]
    assert len(unresolved) == 1, [r.getMessage() for r in unresolved]


def test_included_files_are_not_linted_while_includes_are_off(tmp_path, caplog):
    plugin, page, source = _include_site(tmp_path, includes=False)
    with caplog.at_level(logging.WARNING):
        plugin.on_page_markdown(source, page=page, config={}, files=None)
    # C2-N-003: each directive is reported as include-no-resolver, naming its
    # path; no finding is positioned inside the included file.
    assert not [r for r in caplog.records if "frag.crv:" in r.getMessage()]


# --- 0.2 standard extensions -----------------------------------------------

DETAILS = "::: details\nBody\n:::\n"


def test_a_standard_extension_renders_with_its_standard_renderer():
    out = _render(_plugin(extensions=["carve.details"]), DETAILS)
    assert "<details>" in out


@pytest.mark.parametrize("name", ["details", "math_block", "fenced-render"])
def test_a_0_1_name_reads_as_its_0_2_extension(name):
    from mkdocs_carve.plugin import engine_extensions

    assert engine_extensions([name]) == {
        "details": ["carve.details"],
        "math_block": ["carve.mathBlock"],
        "fenced-render": ["carve.fencedRender.mermaid"],
    }[name]


def _include_page(tmp_path, page_source):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "frag.crv").write_text(DETAILS, encoding="utf-8")
    page_path = docs / "page.crv"
    page_path.write_text(page_source, encoding="utf-8")
    plugin = CarvePlugin()
    plugin.load_config({"includes": True, "extensions": ["details"]})
    plugin.on_config({"docs_dir": str(docs)})
    page = SimpleNamespace(
        file=SimpleNamespace(src_uri="page.crv", abs_src_path=str(page_path))
    )
    return plugin.on_page_markdown(page_source, page=page, config={}, files=None)


def test_the_extension_set_reaches_the_include_path(tmp_path):
    out = _include_page(tmp_path, DETAILS + "\n{{ frag.crv }}\n")
    assert out.count("<details>") == 2


def test_the_extension_set_reaches_an_included_page_alone(tmp_path):
    assert "<details>" in _include_page(tmp_path, "{{ frag.crv }}\n")


def test_lint_receives_the_engine_extensions(monkeypatch):
    import carve

    seen = []
    real = carve.lint

    def spy(source, options=None):
        seen.append((options or {}).get("extensions"))
        return real(source, options)

    monkeypatch.setattr(carve, "lint", spy)
    _render(_plugin(lint=True, extensions=["details"]), "text\n")
    assert seen == [["carve.details"]]


@pytest.mark.parametrize(
    "name,source,visible",
    [
        ("heading_permalinks", "# Hi\n", 'class="permalink"'),
        ("heading-numbers", "# Hi\n", '<span class="section-number">1</span>'),
        ("table_of_contents", "# Hi\n", '<nav class="toc"'),
        ("external_links", "[x](https://example.org)\n", 'target="_blank"'),
        ("autolink", "See https://example.org\n", '<a href="https://example.org">'),
        ("carve.headingReference", "# Hi\n", "<h1>Hi</h1>"),
        ("link_policy", "[x](https://example.org)\n", '<a href="https://example.org">'),
    ],
)
def test_each_navigation_extension_reaches_the_engine(name, source, visible):
    out = _render(_plugin(extensions=[name]), source)
    assert visible in out


@pytest.mark.parametrize(
    "name", ["heading-level-shift", "heading_level_shift", "carve.headingLevelShift"]
)
def test_the_removed_heading_extension_names_its_setting(name):
    with pytest.raises(ValidationError, match="heading_shift: 1"):
        _plugin(extensions=[name])


def test_heading_shift_moves_every_heading():
    assert "<h2>A</h2>" in _render(_plugin(extensions=[], heading_shift=1), "= A\n")
    assert "<h1>A</h1>" in _render(_plugin(extensions=[]), "= A\n")


def test_heading_shift_reaches_a_page_with_includes(tmp_path):
    (tmp_path / "frag.crv").write_text("= B\n", encoding="utf-8")
    out = convert_carve_with_includes(
        "{{ frag.crv }}\n", str(tmp_path), "page.crv", heading_shift=1
    )["output"]
    assert "<h2>B</h2>" in out


@pytest.mark.parametrize("value", [-1, 6, "two"])
def test_heading_shift_refuses_other_values(value):
    errors, _ = CarvePlugin().load_config({"heading_shift": value})
    assert errors


@pytest.mark.parametrize("value", [True, 1.0])
def test_heading_shift_refuses_a_value_equal_to_a_number(value):
    with pytest.raises(ValidationError, match="heading_shift"):
        _plugin(heading_shift=value)


def test_the_0_1_toc_name_places_the_table_where_the_block_stands():
    out = _render(_plugin(extensions=["toc"]), "# A\n\n::: toc\n:::\n\n## B\n")
    assert re.search(r'<h1>A</h1>\s*<nav class="toc"', out)
    assert not out.startswith("<nav")


def test_the_graphviz_name_claims_the_dot_fence_as_in_0_1():
    out = _render(_plugin(extensions=["fenced-render-graphviz"]), "``` dot\ndigraph{a->b}\n```\n")
    assert '<pre class="graphviz"' in out


# --- lint rules ------------------------------------------------------------

# Off by default on every carve-lang the floor admits, so a passing "on" test
# proves the setting reached the engine.
OPT_IN_RULE = "thematic-break-spelling"
OPT_IN_SHAPE = "a\n\n---\n\nb\n"


def _warnings(caplog, plugin, source):
    with caplog.at_level(logging.WARNING):
        _render(plugin, source)
    return [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]


@pytest.mark.parametrize(
    "rules",
    [
        {OPT_IN_RULE: "on"},
        # What PyYAML hands over for a bare `thematic-break-spelling: on`.
        {OPT_IN_RULE: True},
        [OPT_IN_RULE],
    ],
)
def test_lint_rules_turns_an_opt_in_rule_on(caplog, rules):
    assert not _warnings(caplog, _plugin(lint=True), OPT_IN_SHAPE)
    messages = _warnings(caplog, _plugin(lint=True, lint_rules=rules), OPT_IN_SHAPE)
    assert any(f"page.crv:3:1: {OPT_IN_RULE}: " in m for m in messages), messages


@pytest.mark.parametrize("value", ["off", False])
def test_lint_rules_turns_a_default_rule_off(caplog, value):
    rules = {"unattached-block-attribute": value}
    assert not _warnings(caplog, _plugin(lint=True, lint_rules=rules), UNATTACHED)


def test_lint_rules_off_silences_a_parse_channel_finding(caplog):
    source = "{{ part.crv }}\n"
    assert any("include-no-resolver" in m for m in _warnings(caplog, _plugin(lint=True), source))
    caplog.clear()
    rules = {"include-no-resolver": "off"}
    assert not _warnings(caplog, _plugin(lint=True, lint_rules=rules), source)


def test_lint_rules_takes_every_parser_finding():
    # carve-lang 0.2.4 refuses these ids in its own `rules` option.
    assert not _lint_rules_errors(dict.fromkeys(PARSE_FINDINGS, "off"))
    assert not _lint_rules_errors(sorted(PARSE_FINDINGS))


@pytest.mark.parametrize(
    "rule,source",
    [
        ("duplicate-id", "{#a}\nx\n\n{#a}\ny\n"),
        ("unclosed-code-fence", "```\nx\n"),
        ("duplicate-footnote-definition", "a[^a]\n\n[^a]: x\n\n[^a]: y\n"),
    ],
)
def test_lint_rules_mixes_parser_findings_with_lint_rules(caplog, rule, source):
    source = f"{OPT_IN_SHAPE}\n{source}"
    rules = {OPT_IN_RULE: "on"}
    assert any(f": {rule}: " in m for m in _warnings(caplog, _plugin(lint=True), source))
    caplog.clear()
    messages = _warnings(caplog, _plugin(lint=True, lint_rules={**rules, rule: "off"}), source)
    assert any(f": {OPT_IN_RULE}: " in m for m in messages)
    assert not any(f": {rule}: " in m for m in messages), messages


@pytest.mark.parametrize("rules,reported", [({}, True), ({"include-no-resolver": "off"}, False)])
def test_dropped_lint_findings_are_counted(caplog, monkeypatch, rules, reported):
    plugin = _plugin(lint=True, lint_rules=rules)
    # The shape carve-lang 0.2.4 returns; older ones leave the count out.
    monkeypatch.setattr(
        plugin_module.carve, "lint", lambda *_: {"diagnostics": [], "suppressedDiagnostics": 50}
    )
    messages = _warnings(caplog, plugin, "x\n")
    assert any("page.crv: 50 further include warnings suppressed" in m for m in messages) == reported


def _render_with_includes(tmp_path, caplog, **options):
    plugin = CarvePlugin()
    errors, warnings = plugin.load_config({"includes": True, **options})
    assert not errors and not warnings, (errors, warnings)
    plugin.on_config({"docs_dir": str(tmp_path)})
    source = "{{ missing.crv }}\n"
    (tmp_path / "index.crv").write_text(source, encoding="utf-8")
    page = SimpleNamespace(
        file=SimpleNamespace(src_uri="index.crv", abs_src_path=str(tmp_path / "index.crv"))
    )
    caplog.clear()
    with caplog.at_level(logging.WARNING):
        plugin.on_page_markdown(source, page=page, config={}, files=None)
    return [r.getMessage() for r in caplog.records]


def test_lint_rules_off_silences_an_include_warning(tmp_path, caplog):
    assert any("include-not-found" in m for m in _render_with_includes(tmp_path, caplog, lint=True))
    rules = {"include-not-found": "off"}
    assert not _render_with_includes(tmp_path, caplog, lint=True, lint_rules=rules)
    # Without lint the setting does nothing, as documented.
    messages = _render_with_includes(tmp_path, caplog, lint_rules=rules)
    assert any("include-not-found" in m for m in messages)


def test_lint_rules_without_lint_logs_nothing(caplog):
    rules = {OPT_IN_RULE: "on"}
    assert not _warnings(caplog, _plugin(lint_rules=rules), OPT_IN_SHAPE)


def test_lint_rules_reach_included_files(tmp_path, caplog):
    (tmp_path / "part.crv").write_text(OPT_IN_SHAPE, encoding="utf-8")
    plugin = CarvePlugin()
    errors, warnings = plugin.load_config(
        {"lint": True, "includes": True, "lint_rules": [OPT_IN_RULE]}
    )
    assert not errors and not warnings, (errors, warnings)
    plugin.on_config({"docs_dir": str(tmp_path)})
    source = "{{ part.crv }}\n"
    (tmp_path / "index.crv").write_text(source, encoding="utf-8")
    page = SimpleNamespace(
        file=SimpleNamespace(src_uri="index.crv", abs_src_path=str(tmp_path / "index.crv"))
    )
    with caplog.at_level(logging.WARNING):
        plugin.on_page_markdown(source, page=page, config={}, files=None)
    messages = [r.getMessage() for r in caplog.records]
    assert any(f"index.crv: part.crv:3:1: {OPT_IN_RULE}" in m for m in messages), messages


def _lint_rules_errors(rules):
    errors, _ = CarvePlugin().load_config({"lint": True, "lint_rules": rules})
    return [str(error) for _, error in errors]


def test_an_unknown_lint_rule_is_refused_before_any_page():
    assert _lint_rules_errors({"no-such-rule": "on"}) == ["unknown rule no-such-rule"]


@pytest.mark.parametrize("value", ["warn", 1, None])
def test_a_lint_rule_state_other_than_on_or_off_is_refused(value):
    errors = _lint_rules_errors({"heading-marker-mixed": value})
    assert errors == [f"'heading-marker-mixed': {value!r}: expected a rule id set to on or off"]


@pytest.mark.parametrize(
    "rules", ["heading-marker-mixed", False, 0, "", [{"heading-marker-mixed": "on"}], [["a"]]]
)
def test_lint_rules_of_the_wrong_shape_is_refused(rules):
    assert _lint_rules_errors(rules) == [
        "expected a mapping of rule ids to on or off, or a list of rule ids"
    ]


@pytest.mark.parametrize("rules", [None, {}, []])
def test_empty_lint_rules_pass_nothing(rules):
    assert not _lint_rules_errors(rules)


def test_a_yaml_on_in_mkdocs_yml_turns_the_rule_on(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "index.crv").write_text(OPT_IN_SHAPE, encoding="utf-8")
    (tmp_path / "mkdocs.yml").write_text(
        "site_name: t\nplugins:\n  - carve:\n      lint: true\n"
        f"      lint_rules:\n        {OPT_IN_RULE}: on\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "mkdocs", "build", "--strict"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
    )
    assert result.returncode != 0
    assert OPT_IN_RULE in result.stderr
