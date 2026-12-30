"""MkDocs plugin that renders Carve (`.crv`) source files as pages.

Carve is a lightweight markup language. This plugin teaches MkDocs to treat
`.crv` files as documentation pages and converts them to HTML via
the `carve` engine (python-carve), so the active MkDocs theme wraps the output
exactly like a normal Markdown page.

Design notes
------------

* MkDocs natively decides a page's destination path and URL from the source
  file's *extension* (only ``.md`` and friends count as documentation pages)
  and from ``use_directory_urls``. Rather than hand-roll those rules (the
  proof-of-concept did, and it was brittle), this plugin reuses MkDocs' own
  algorithm: it marks each Carve ``File`` as a documentation page and recomputes
  ``dest_uri``/``url`` with the same posixpath logic MkDocs applies to Markdown.
  That gives correct output for ``index`` pages, nested folders, ``README``
  files, and both ``use_directory_urls`` modes for free.

* The Carve ``File`` keeps its original ``.crv`` ``src_uri``. Nav
  entries in ``mkdocs.yml`` are resolved by ``src_uri``, so a ``nav`` line such
  as ``- Guide: guide/intro.crv`` keeps working without translation. Keeping a
  single canonical key per file also avoids the double-build that an aliased
  extra key in the ``Files`` collection would cause.

* Conversion happens in ``on_page_markdown``. MkDocs' Markdown step would read
  Markdown syntax in the converted fragment, so the page's own ``render`` is
  replaced for a Carve page. See ``mkdocs_carve.page``.

* The symbol map that turns `:smile:` into an emoji is resolved once, in
  ``on_config``, and never per page. That is a cost decision - the emoji table
  has thousands of entries - but it is also the security boundary: a map
  built before any page exists cannot have been influenced by page content.
  See ``mkdocs_carve.symbols`` for why that matters (the values are emitted
  RAW).

* Include expansion is the engine's, never this plugin's. ``include_root`` is
  handed to the engine's ``includes`` option as the site wrote it, so the
  resolver's own refusal of a relative root is what fires. Only the default,
  derived from ``docs_dir``, is absolutized here.

* The engine is Carve 0.2 (carve-py ``main``). Raw HTML is escaped unless the
  site sets ``raw_html``. Extensions are the engine's 0.2 standard
  extensions; a 0.1 name is read as its 0.2 counterpart.
"""

from __future__ import annotations

import bisect
import codecs
import functools
import json
import os
import posixpath
import re
import tempfile
import unicodedata
from typing import Any, Dict, List, Optional
from urllib.parse import quote

import carve
from markdown.util import parseBoolValue
from mkdocs.config import config_options
from mkdocs.config.base import ValidationError
from mkdocs.exceptions import ConfigurationError, PluginError
from mkdocs.plugins import BasePlugin, CombinedEvent, event_priority, get_plugin_logger
from mkdocs.structure.files import set_exclusions
from mkdocs.structure.pages import Page

from mkdocs_carve import page as page_module
from mkdocs_carve import symbols as symbols_module

log = get_plugin_logger(__name__)

#: Source extensions this plugin claims as Carve documentation pages.
CARVE_SUFFIXES = (".crv",)

#: Extensions enabled by default.
DEFAULT_EXTENSIONS: list = ["heading_permalinks"]

#: The 0.2 standard extensions each 0.1 extension name stands for. A name
#: missing here and not starting with ``carve.`` reaches the engine as written.
LEGACY_EXTENSIONS: Dict[str, list] = {
    "autolink": ["carve.autolink"],
    "citations": ["carve.references"],
    "code-callouts": ["carve.codeCallouts"],
    "code-group": ["carve.codeGroup"],
    "color-swatch": ["carve.colorSwatch"],
    "details": ["carve.details"],
    "external-links": ["carve.externalLinks"],
    "fenced-render": ["carve.fencedRender.mermaid"],
    "fenced-render-abc": ["carve.fencedRender.abc"],
    "fenced-render-chart": ["carve.fencedRender.chart"],
    "fenced-render-d2": ["carve.fencedRender.d2"],
    "fenced-render-graphviz": ["carve.fencedRender.graphviz", "carve.fencedRender.dot"],
    "fenced-render-plantuml": ["carve.fencedRender.plantuml", "carve.fencedRender.puml"],
    "fenced-render-vega-lite": ["carve.fencedRender.vega-lite"],
    "fenced-render-wavedrom": ["carve.fencedRender.wavedrom"],
    "glossary": ["carve.glossary"],
    "heading-numbers": ["carve.headingNumbers"],
    "heading-permalinks": ["carve.headingPermalinks"],
    "heading-reference": ["carve.headingReference"],
    "img-fence": ["carve.imgFence.img", "carve.imgFence.image"],
    "index": ["carve.index"],
    "link-policy": ["carve.linkPolicy"],
    "list-table": ["carve.listTable"],
    "math-block": ["carve.mathBlock"],
    "semantic-span": ["carve.semanticSpan"],
    "smart-quotes": ["carve.smartQuotes"],
    "spoiler": ["carve.spoiler", "carve.spoilerBlock"],
    "tab-normalize": ["carve.tabNormalize"],
    "table-of-contents": ["carve.toc"],
    "tabs": ["carve.tabs"],
    "toc": ["carve.tocPlacement"],
    "wikilinks": ["carve.wiki"],
}

#: Carve 0.2 replaced this extension with the render option ``headingShift``.
REMOVED_HEADING_SHIFT = (
    "heading-level-shift",
    "heading_level_shift",
    "carve.headingLevelShift",
)

#: The parser's own finding codes (the ``parse`` channel of the engine's catalog).
#: carve-lang 0.2.4 refuses them in ``rules``, so ``off`` is applied here.
PARSE_FINDINGS = frozenset(
    {
        "delimited-table-malformed",
        "duplicate-abbreviation-definition",
        "duplicate-footnote-definition",
        "duplicate-id",
        "duplicate-link-reference-definition",
        "duplicate-snippet",
        "fence-opener-fallback",
        "fence-title-syntax",
        "include-budget",
        "include-cols-duplicate",
        "include-cols-invalid",
        "include-cycle",
        "include-depth",
        "include-heading-clamp",
        "include-lines-out-of-range",
        "include-no-resolver",
        "include-non-text",
        "include-not-found",
        "include-option-invalid",
        "include-outside-root",
        "include-region-invalid",
        "include-rows-out-of-range",
        "include-section",
        "include-selection-conflict",
        "include-unreadable",
        "unclosed-code-fence",
        "unclosed-comment-fence",
        "unclosed-container-fence",
        "unclosed-frontmatter",
    }
)

#: Standard extensions without a standard renderer in the engine.
_NO_RENDERER = {"carve.cite"}


def _targets(name: str) -> list:
    """The 0.2 standard extension names one configured ``name`` stands for."""
    if name in REMOVED_HEADING_SHIFT:
        raise ValueError(
            f"{name} is no extension in Carve 0.2; set heading_shift: 1 instead"
        )
    if name.startswith("carve."):
        return [name]
    return LEGACY_EXTENSIONS.get(name.replace("_", "-"), [name])


def engine_extensions(names: Optional[list]) -> list:
    """The 0.2 standard extension names for the configured ``names``.

    0.1 names are accepted in either spelling (``math_block``, ``math-block``).
    """
    resolved: list = []
    for name in names or []:
        resolved.extend(t for t in _targets(name) if t not in resolved)
    return resolved


def _entries(
    names: Optional[list], options: Optional[Dict[str, Dict[str, Any]]]
) -> list:
    """The engine ``extensions`` list: a name, or a configured entry with options."""
    configured: Dict[str, Dict[str, Any]] = {}
    for name, values in (options or {}).items():
        for target in _targets(name):
            configured[target] = values
    return [
        {"name": n, "options": configured[n]} if n in configured else n
        for n in engine_extensions(names)
    ]


def _extension_options(entries: list) -> Dict[str, Any]:
    """The engine options that enable ``entries`` with their standard renderers."""
    if not entries:
        return {}
    names = [e if isinstance(e, str) else e["name"] for e in entries]
    return {
        "extensions": entries,
        "renderers": {n: "standard" for n in names if n not in _NO_RENDERER},
    }


def _options(
    symbols: Optional[Dict[str, str]],
    raw_html: bool,
    extensions: Optional[list] = None,
    extension_options: Optional[Dict[str, Dict[str, Any]]] = None,
    heading_shift: int = 0,
) -> Dict[str, Any]:
    """The Carve 0.2 option map for a render."""
    options: Dict[str, Any] = _extension_options(_entries(extensions, extension_options))
    if symbols is not None:
        options["symbols"] = symbols
    if raw_html:
        options["rawHtml"] = True
    if heading_shift:
        options["headingShift"] = heading_shift
    return options


def convert_carve(
    source: str,
    extensions: Optional[list] = None,
    symbols: Optional[Dict[str, str]] = None,
    extension_options: Optional[Dict[str, Dict[str, Any]]] = None,
    raw_html: bool = False,
    heading_shift: int = 0,
) -> str:
    """Convert a Carve source string into an HTML fragment.

    ``extensions`` is the list of carve extension names to enable, each with
    its standard renderer. ``None`` means the core renderer. A 0.1 name is read
    as its 0.2 counterpart (``LEGACY_EXTENSIONS``). ``extension_options`` maps a
    configured name to its options, which reach the engine as written.

    ``symbols`` maps a `:name:` symbol to what it renders as. ``None`` leaves
    the engine's own default behavior, under which every `:name:` stays
    literal. Values are emitted RAW by the engine and must therefore come from
    the site's own configuration - see ``mkdocs_carve.symbols``.

    ``raw_html`` lets `=html` blocks and spans through verbatim; the 0.2
    default escapes them. ``heading_shift`` moves every heading down by this
    many levels, 0 to 5.
    """
    options = _options(symbols, raw_html, extensions, extension_options, heading_shift)
    return carve.render(source, options)["html"]


def convert_carve_with_includes(
    source: str,
    include_root: str,
    source_path: str,
    extensions: Optional[list] = None,
    symbols: Optional[Dict[str, str]] = None,
    extension_options: Optional[Dict[str, Dict[str, Any]]] = None,
    raw_html: bool = False,
    heading_shift: int = 0,
) -> Dict[str, Any]:
    """Convert Carve source with `{{ path }}` includes expanded from disk.

    ``include_root`` reaches the engine unchanged. ``source_path`` is the
    document's identity relative to that root; every path the engine reports
    back is relative to it too, so a message shown to a reader carries no host
    directory layout.

    Returns ``output`` (the HTML), ``warnings`` (the engine's include
    diagnostics) and ``suppressed_warnings``.
    """
    options = _options(symbols, raw_html, extensions, extension_options, heading_shift)
    options["includes"] = {"root": include_root, "file": source_path}
    result = carve.render(source, options, diagnostics=True)
    warnings = [
        {"rule": d["code"], "message": d["message"], "file": d.get("file")}
        for d in result.get("diagnostics", [])
        if d["code"].startswith("include-") and d.get("channel") == "parse"
    ]
    # Nothing was dropped from an empty list, so such a page is not parsed again.
    suppressed = result.get("suppressedDiagnostics", 0) if warnings else 0
    if suppressed:
        # The render's count also holds losses that have nothing to do with includes.
        settings = {"extensions": engine_extensions(extensions), "includes": options["includes"]}
        parsed = carve.parse(source, settings, diagnostics=True, positions=False)
        suppressed = parsed.get("suppressedDiagnostics", 0)
    return {
        "output": result["html"],
        "warnings": warnings,
        "suppressed_warnings": suppressed,
    }


def _user_spelling(message: str, options: Optional[Dict[str, Dict[str, Any]]]) -> str:
    """``message`` with each engine option name in the spelling ``mkdocs.yml`` used.

    The engine reports ``newWindow`` for a ``new_window`` the site wrote.
    """
    for values in (options or {}).values():
        for key in values:
            if not isinstance(key, str):
                continue
            head, *rest = key.split("_")
            camel = head + "".join(part.title() for part in rest)
            if camel != key:
                message = re.sub(rf"\b{re.escape(camel)}\b", lambda _: key, message)
    return message


class SourceIndex:
    """Line and column lookups in one source, by UTF-8 byte offset."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._starts = [0]
        for line in data.split(b"\n"):
            self._starts.append(self._starts[-1] + len(line) + 1)

    def position(self, offset: int) -> tuple[int, int]:
        """The 1-based line and character column of ``offset``."""
        offset = max(offset, 0)
        line = bisect.bisect_right(self._starts, offset, hi=len(self._starts) - 1)
        before = self._data[self._starts[line - 1] : offset]
        if line == 1:
            before = before.removeprefix(codecs.BOM_UTF8)
        return line, len(before.decode("utf-8", errors="ignore")) + 1


def split_extensions(
    entries: list,
) -> tuple[list, Optional[Dict[str, Dict[str, Any]]]]:
    """Split the ``extensions`` setting into names and per-extension options.

    An entry is either a name or a one-key mapping from a name to its options,
    the shape MkDocs itself uses for ``markdown_extensions``.
    """
    names: list = []
    options: Dict[str, Dict[str, Any]] = {}
    for entry in entries:
        if isinstance(entry, str):
            names.append(entry)
            continue
        if not isinstance(entry, dict) or len(entry) != 1:
            raise SettingError(
                f"extensions: {entry!r}: an entry is a name, or a mapping of "
                "one name to its options"
            )
        ((name, value),) = entry.items()
        if not isinstance(name, str) or not isinstance(value, (dict, type(None))):
            raise SettingError(f"extensions: {name!r}: options must be a mapping")
        names.append(name)
        if value:
            options[name] = dict(value)
    return names, options or None


def _is_carve_path(src_uri: str) -> bool:
    return src_uri.endswith(CARVE_SUFFIXES)


def _carve_dest_uri(file: Any, use_directory_urls: bool) -> str:
    """Compute the destination URI for a Carve file the way MkDocs does for `.md`.

    Mirrors ``mkdocs.structure.files.File._get_dest_path``: the page name
    (extension-stripped stem) plus ``use_directory_urls`` fully determine the
    layout, independent of the source extension.
    """
    parent, _ = posixpath.split(file.src_uri)
    name = file.name  # stem without extension; "README" already maps to "index"
    if not use_directory_urls or name == "index":
        # index.crv => index.html ; foo.crv => foo.html
        return posixpath.join(parent, name + ".html")
    # foo.crv => foo/index.html
    return posixpath.join(parent, name, "index.html")


def _carve_url(dest_uri: str, use_directory_urls: bool) -> str:
    """Compute the public URL from a destination URI, matching MkDocs' rule."""
    dirname, filename = posixpath.split(dest_uri)
    if use_directory_urls and filename == "index.html":
        return quote((dirname or ".") + "/")
    return quote(dest_uri)


def _is_readme_beside_index(readme: Any, index: Any) -> bool:
    folder = posixpath.dirname(index.src_uri)
    stems = [posixpath.splitext(f.src_uri)[0] for f in (readme, index)]
    return stems == [posixpath.join(folder, "README"), posixpath.join(folder, "index")]


def _touch(path: str) -> Any:
    """Create the file if it is missing, and return what identifies it on its file system."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8"):
        pass
    found = os.stat(path)
    return found.st_dev, found.st_ino


def _written_files(names: List[str], site_dir: str) -> Dict[str, Any]:
    """Map each destination to the file it names below ``site_dir``.

    Only the file system knows whether it takes two spellings for one name, so
    this creates them in a temporary folder there, without the parts they share.
    """
    parts = zip(*(name.split("/") for name in names))
    spellings = zip(*(part for part in parts if len(set(part)) > 1))
    folder = os.path.abspath(site_dir)
    while not os.path.isdir(folder) and os.path.dirname(folder) != folder:
        folder = os.path.dirname(folder)
    try:
        with tempfile.TemporaryDirectory(prefix="mkdocs-carve-", dir=folder) as probe:
            return {
                name: _touch(os.path.join(probe, *spelling))
                for name, spelling in zip(names, spellings)
            }
    except OSError:
        return {name: name for name in names}


def _files_by_destination(files: Any, site_dir: str) -> List[List[Any]]:
    """The files that share a destination with a Carve page, that page included."""
    similar: Dict[str, List[Any]] = {}
    for file in files:
        key = unicodedata.normalize("NFD", file.dest_uri).casefold()
        similar.setdefault(unicodedata.normalize("NFD", key), []).append(file)
    groups: List[List[Any]] = []
    for candidates in similar.values():
        names = list(dict.fromkeys(f.dest_uri for f in candidates))
        if len(candidates) == 1 or not any(_is_carve_path(f.src_uri) for f in candidates):
            continue
        written = _written_files(names, site_dir) if len(names) > 1 else {names[0]: None}
        shared: Dict[Any, List[Any]] = {}
        for file in candidates:
            shared.setdefault(written[file.dest_uri], []).append(file)
        groups.extend(
            group
            for group in shared.values()
            if len(group) > 1 and any(_is_carve_path(f.src_uri) for f in group)
        )
    return groups


def _drop_conflicting_pages(files: Any, config: Any, preview: bool = False) -> None:
    """Make sure that no other file takes the place of a Carve page.

    MkDocs settles this between Markdown files before the plugin promotes the
    Carve ones: a README gives way to an index. An excluded file is not written,
    but stays in the list, where links to it are looked up. A preview also writes
    drafts, which must not stop it, so there a conflict is only a warning.
    """
    groups = _files_by_destination(files, config["site_dir"])
    if not groups:
        return
    # MkDocs applies `exclude_docs` to files from other plugins only after this hook.
    set_exclusions(files, config)
    for group in groups:
        written = [f for f in group if f.inclusion.is_included()]
        for index in list(written):
            for readme in [f for f in written if _is_readme_beside_index(f, index)]:
                log.warning(
                    "Excluding '%s' from the site because it conflicts with '%s'.",
                    readme.src_uri,
                    index.src_uri,
                )
                written.remove(readme)
                group.remove(readme)
                files.remove(readme)
        if len(written) > 1 and any(_is_carve_path(f.src_uri) for f in written):
            first, second = written[:2]
            raise PluginError(
                f"carve: '{first.src_uri}' and '{second.src_uri}' would both be written to "
                f"'{first.dest_uri}'. Rename one of them, or leave it out with exclude_docs."
            )
        if preview:
            served = [f for f in group if f.inclusion.is_in_serve()]
            if len(served) > 1 and any(_is_carve_path(f.src_uri) for f in served):
                log.warning(
                    "%s are written to '%s' in this preview, because drafts are built too, so "
                    "only one of them is shown. Rename one, or leave it out with exclude_docs.",
                    " and ".join(f"'{f.src_uri}'" for f in served),
                    served[0].dest_uri,
                )


class SettingError(ValidationError, ConfigurationError):
    """A setting refused after MkDocs' own validation, shown without a traceback."""


def _engine_rules(rules: Dict[str, str]) -> Dict[str, str]:
    """The entries of ``rules`` that the engine's ``rules`` option takes."""
    return {name: state for name, state in rules.items() if name not in PARSE_FINDINGS}


class LintRules(config_options.BaseConfigOption):
    """The ``lint_rules`` setting: rule ids mapped to ``on`` or ``off``.

    YAML 1.1 reads a bare ``on`` or ``off`` as a boolean, so both spellings
    are accepted. A probe lint turns an unknown rule id into a configuration
    error instead of a failure on the first page.
    """

    def run_validation(self, value: Any) -> Optional[Dict[str, str]]:
        if value is None:
            return None
        if isinstance(value, list) and all(isinstance(name, str) for name in value):
            value = dict.fromkeys(value, "on")
        if not isinstance(value, dict):
            raise ValidationError("expected a mapping of rule ids to on or off, or a list of rule ids")
        if not value:
            return None
        rules: Dict[str, str] = {}
        for name, state in value.items():
            if isinstance(state, bool):
                state = "on" if state else "off"
            if not isinstance(name, str) or state not in ("on", "off"):
                raise ValidationError(f"{name!r}: {state!r}: expected a rule id set to on or off")
            rules[name] = state
        try:
            carve.lint("", {"rules": _engine_rules(rules)})
        except ValueError as error:
            message = str(error).removeprefix("option rules: ")
            # The wording of carve-lang 0.2.4, which means the same.
            message = re.sub("^invalid rule ", "unknown rule ", message)
            raise ValidationError(message) from error
        return rules


class CarvePlugin(BasePlugin):
    """Render `.crv` pages through the carve engine."""

    config_scheme = (
        (
            "extensions",
            config_options.ListOfItems(
                config_options.Type((str, dict)), default=list(DEFAULT_EXTENSIONS)
            ),
        ),
        # Off by default: an existing `--strict` build would start failing on
        # warnings it never saw before.
        ("lint", config_options.Type(bool, default=False)),
        # A map of a rule id to `on` or `off`, or a list of
        # ids to turn on. Style rules are opt-in since carve-lang 0.2.3.
        ("lint_rules", LintRules()),
        # Off by default: a bundled table would decide for the site what
        # `:smile:` means, and a site that has not asked for emoji should get
        # the engine's own behavior unchanged.
        ("emoji", config_options.Choice(symbols_module.MODES, default="none")),
        # Either the mapping itself, or a path to a JSON file holding one. The
        # file form exists because a project's own symbols are usually a long
        # list, and a long list in the middle of `mkdocs.yml` hides everything
        # after it.
        ("symbols", config_options.Type((dict, str), default=None)),
        # Off by default: expansion reads files a string conversion never
        # touches, so a site opts into it rather than discovering it.
        ("includes", config_options.Type(bool, default=False)),
        # An explicit containment root. Left unset, the root is `docs_dir`.
        ("include_root", config_options.Type(str, default=None)),
        # Off by default, the Carve 0.2 default: `=html` blocks and spans are
        # escaped unless the site's own authors write every page.
        ("raw_html", config_options.Type(bool, default=False)),
        # The engine's `headingShift`, for themes that own the page's `<h1>`.
        ("heading_shift", config_options.Choice((0, 1, 2, 3, 4, 5), default=0)),
    )

    #: Resolved in ``on_config`` and reused for every page. ``None`` means
    #: "pass nothing", which is not the same as an empty map.
    _symbols: Optional[Dict[str, str]] = None

    #: The containment root, or ``None`` when expansion is off.
    _include_root: Optional[str] = None

    #: Extension names and per-extension options, split once.
    _extension_settings: Optional[
        tuple[Optional[list], Optional[Dict[str, Dict[str, Any]]]]
    ] = None

    #: Whether ``mkdocs serve`` is running, which also writes drafts.
    _preview: bool = False

    def on_config(self, config):
        """Resolve the symbol map once, before any page is rendered.

        Doing this here rather than per page is what makes the trust boundary
        checkable: the only inputs are `mkdocs.yml`, a JSON file it names, and
        an installed emoji database. No page has been read yet, so no page can
        have contributed a value - which matters because the engine emits
        these values RAW.
        """
        shift = self.config["heading_shift"]
        # `Choice` compares with `==`, so `true` and `1.0` pass as 1.
        if type(shift) is not int:
            raise SettingError(f"heading_shift: {shift!r}: expected a number from 0 to 5")
        extra = self._read_symbols(self.config.get("symbols"), config)
        index, options = self._site_emoji_index(config)
        try:
            self._symbols = symbols_module.build(
                self.config["emoji"], extra, index, options, self._keeps_selectors(config)
            )
        except symbols_module.SymbolError as error:
            raise SettingError(str(error)) from error
        self._include_root = self._resolve_include_root(config)
        self._extension_settings = self._resolve_extensions()
        return config

    def _resolve_extensions(
        self,
    ) -> tuple[Optional[list], Optional[Dict[str, Dict[str, Any]]]]:
        """Split and check the ``extensions`` setting once, before any page.

        A probe render surfaces an unknown name or option as a configuration
        error instead of a failure on the first page that uses it.
        """
        names, options = self._split_extensions()
        if not names:
            return None, None
        try:
            convert_carve("", extensions=names, extension_options=options)
        except (TypeError, ValueError) as error:
            raise SettingError(f"extensions: {_user_spelling(str(error), options)}") from error
        return names, options

    def _split_extensions(
        self,
    ) -> tuple[Optional[list], Optional[Dict[str, Dict[str, Any]]]]:
        names, options = split_extensions(self.config["extensions"] or [])
        return names or None, options

    def _resolve_include_root(self, config: Any) -> Optional[str]:
        """The containment root for this build, or ``None`` when includes are off.

        A configured value is handed to the engine exactly as written. The
        resolver refuses a relative root, and that refusal is what keeps
        containment off the process working directory - absolutizing here would
        mean it never fires. The derived default has no such history: it is
        this plugin's own value, so it is absolutized.
        """
        if not self.config["includes"]:
            return None
        configured = self.config["include_root"]
        root = configured if configured else os.path.abspath(config["docs_dir"])
        try:
            carve.render("", {"includes": {"root": root}})
        except ValueError as error:
            raise SettingError(f"include_root: {error}") from error
        return root

    @staticmethod
    def _site_emoji_index(config: Any) -> tuple[Optional[Any], Optional[dict]]:
        """The emoji index this site's MARKDOWN pages use, when it set one.

        Material for MkDocs points `pymdownx.emoji` at its own extended index,
        so a site on Material resolves more names in a `.md` page than the
        stock table holds. Reading the same setting here is the whole point of
        not bundling a table: the two page types resolve `:name:` through one
        database or they drift.

        The `options` sub-key comes along with it, because that is what
        `pymdownx` passes the factory - Material reads its custom-icon paths
        from there, so an index called without them builds a different table
        than the Markdown pages get.

        Anything unexpected in either setting falls back rather than failing
        the build: they belong to another extension, and this plugin is not
        the right place to validate them.
        """
        try:
            emoji_config = config["mdx_configs"]["pymdownx.emoji"]
            configured = emoji_config["emoji_index"]
        except (KeyError, TypeError):
            return None, None
        if not callable(configured):
            return None, None
        options = emoji_config.get("options") if hasattr(emoji_config, "get") else None
        return configured, options if isinstance(options, dict) else None

    @staticmethod
    def _keeps_selectors(config: Any) -> bool:
        """Whether this site's Markdown pages keep the variation selector of an emoji."""
        try:
            removes = config["mdx_configs"]["pymdownx.emoji"]["remove_variation_selector"]
        except (KeyError, TypeError):
            return True
        return not parseBoolValue(removes, fail_on_errors=False)

    @staticmethod
    def _read_symbols(raw: Any, config: Any) -> Optional[Dict[str, str]]:
        """The `symbols` setting, with the file form read from disk."""
        if raw is None or raw == "" or raw == {}:
            return None

        if isinstance(raw, str):
            # Relative to `mkdocs.yml`, the file the path was written in -
            # never to `docs_dir`, so a symbol map can never be mistaken for
            # page content and shipped into the built site.
            #
            # A config assembled in memory has no file, and then the working
            # directory IS the base. Deriving it from `dirname(abspath("."))`
            # would land one directory ABOVE the working directory instead.
            config_file = config.get("config_file_path") if hasattr(config, "get") else None
            base = os.path.dirname(os.path.abspath(config_file)) if config_file else os.getcwd()
            path = os.path.join(base, raw)
            try:
                with open(path, encoding="utf-8") as handle:
                    data = json.load(handle)
            except OSError as error:
                raise SettingError(f"symbols: {raw}: {error}") from error
            except json.JSONDecodeError as error:
                raise SettingError(f"symbols: {raw}: {error}") from error
        else:
            data = raw

        if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in data.items()
        ):
            where = f"symbols: {raw}" if isinstance(raw, str) else "symbols"
            raise SettingError(f"{where}: must map a name to a string")
        return dict(data)

    def _promote_carve_files(self, files, *, config):
        """Promote Carve source files to documentation pages.

        Each `.crv` ``File`` is marked as a documentation page and
        has its ``dest_uri`` / ``url`` recomputed using MkDocs' own Markdown
        layout rules, so it slots into the build like any `.md` page.
        """
        use_directory_urls = config["use_directory_urls"]
        for file in files:
            src_uri = file.src_uri or ""
            if not _is_carve_path(src_uri):
                continue

            # MkDocs only treats Markdown extensions as documentation pages.
            # Force this Carve file to count as one.
            file.is_documentation_page = lambda: True  # type: ignore[method-assign]

            dest_uri = _carve_dest_uri(file, use_directory_urls)
            # Setting dest_uri also refreshes abs_dest_path via MkDocs internals.
            file.dest_uri = dest_uri
            file.abs_dest_path = posixpath.normpath(
                posixpath.join(file.dest_dir, dest_uri)
            )
            file.url = _carve_url(dest_uri, use_directory_urls)
            if self._include_root:
                # `--dirty` compares the page's own time stamp, not its includes'.
                file.is_modified = lambda: True  # type: ignore[method-assign]
        return files

    def on_startup(self, *, command, dirty):
        """Remember whether this is a preview, which also writes drafts."""
        # MkDocs passes "build" for `serve --clean`, which leaves drafts out.
        self._preview = command == "serve"

    # MkDocs recommends -100 for the last handler, and this one looks at the result.
    @event_priority(-200)
    def _check_destinations(self, files, *, config):
        """Check the destinations once other plugins have added their pages."""
        _drop_conflicting_pages(files, config, self._preview)
        return files

    on_files = CombinedEvent(_promote_carve_files, _check_destinations)

    # After every other plugin, since one of them may return another page.
    @event_priority(-200)
    def on_pre_page(self, page, *, config, files):
        """Read a Carve page without MkDocs' own metadata syntax."""
        own_reader = getattr(page.read_source, "__func__", None) is not Page.read_source
        if _is_carve_path(getattr(page.file, "src_uri", "") or "") and not own_reader:
            page.read_source = functools.partial(page_module.read_source, page)
        return page

    def on_page_markdown(self, markdown, *, page, config, files):
        """Convert Carve source to HTML before the Markdown step runs.

        The page gets a ``render`` of its own, so the returned HTML reaches the
        theme template without a Markdown pass.
        """
        src_uri = getattr(page.file, "src_uri", "") or ""
        if not _is_carve_path(src_uri):
            return markdown
        if self._extension_settings is None:
            self._extension_settings = self._split_extensions()
        extensions, options = self._extension_settings
        abs_src_path = getattr(page.file, "abs_src_path", None)
        expand = bool(self._include_root and abs_src_path)
        markdown = getattr(page, "carve_head", "") + markdown
        self._replace_render(page, markdown, expand)
        if self.config["lint"]:
            self._lint(
                markdown,
                extensions,
                src_uri,
                os.path.relpath(abs_src_path, self._include_root) if expand else None,
            )
        if not expand:
            return convert_carve(
                markdown,
                extensions=extensions,
                symbols=self._symbols,
                extension_options=options,
                raw_html=self.config["raw_html"],
                heading_shift=self.config["heading_shift"],
            )

        result = convert_carve_with_includes(
            markdown,
            self._include_root,
            os.path.relpath(abs_src_path, self._include_root).replace(os.sep, "/"),
            extensions=extensions,
            symbols=self._symbols,
            extension_options=options,
            raw_html=self.config["raw_html"],
            heading_shift=self.config["heading_shift"],
        )
        self._report(result, src_uri)
        return result["output"]

    def _replace_render(self, page: Any, source: str, expand: bool) -> None:
        """Let ``page`` keep its converted HTML instead of running Markdown on it."""
        names, _ = self._extension_settings or (None, None)
        settings: Dict[str, Any] = {"extensions": engine_extensions(names)}
        if expand:
            file = os.path.relpath(page.file.abs_src_path, self._include_root)
            settings["includes"] = {"root": self._include_root, "file": file.replace(os.sep, "/")}
        tree = carve.parse(source, settings, positions=False)["tree"]
        page.render = functools.partial(
            page_module.render, page, self.config["heading_shift"], *page_module.outline_of(tree)
        )

    def _lint(
        self,
        source: str,
        extensions: Optional[list],
        src_uri: str,
        source_path: Optional[str],
    ) -> None:
        """Log each lint finding as a build warning, so `--strict` fails on it.

        With includes on, the pass also lints every included file. A directive
        that stays literal is left to ``_report``, which already warns about
        it from the render, so it is not reported twice.
        """
        options: Dict[str, Any] = {}
        resolved = engine_extensions(extensions)
        if resolved:
            options["extensions"] = resolved
        rules = self.config["lint_rules"] or {}
        if engine_rules := _engine_rules(rules):
            options["rules"] = engine_rules
        if source_path is not None:
            source_path = source_path.replace(os.sep, "/")
            options["includes"] = {"root": self._include_root, "file": source_path}
        sources: Dict[str, SourceIndex] = {}
        result = carve.lint(source, options)
        for warning in result["diagnostics"]:
            origin = warning.get("file")
            if source_path is not None and warning["code"].startswith("include-"):
                continue
            # `rules` turns off lint findings only; the engine still emits the parser's.
            if rules.get(warning["code"]) == "off":
                continue
            included = origin if origin != source_path else None
            key = included or ""
            if key not in sources:
                sources[key] = SourceIndex(self._included_bytes(key) if key else source.encode())
            offset = warning.get("range", {}).get("startOffset", 0)
            line, column = sources[key].position(offset)
            if included:
                log.warning(
                    "%s: %s:%d:%d: %s: %s",
                    src_uri,
                    included,
                    line,
                    column,
                    warning["code"],
                    warning["message"],
                )
                continue
            log.warning(
                "%s:%d:%d: %s: %s", src_uri, line, column, warning["code"], warning["message"]
            )

        # Only include findings are capped, and with includes on `_report` counts those.
        suppressed = result.get("suppressedDiagnostics", 0)
        if suppressed and source_path is None and rules.get("include-no-resolver") != "off":
            log.warning("%s: %d further include warnings suppressed", src_uri, suppressed)

    def _included_bytes(self, origin: str) -> bytes:
        with open(os.path.join(self._include_root or "", origin), "rb") as handle:
            return handle.read()

    def _report(self, result: Dict[str, Any], src_uri: str) -> None:
        """Log what expansion degraded, located on the page that asked for it."""
        rules = (self.config["lint"] and self.config["lint_rules"]) or {}
        for warning in result["warnings"]:
            if rules.get(warning["rule"]) == "off":
                continue
            origin = warning.get("file")
            where = src_uri if not origin or origin == src_uri else f"{src_uri} ({origin})"
            log.warning("%s: %s: %s", where, warning["rule"], warning["message"])
        suppressed = result["suppressed_warnings"]
        if suppressed:
            log.warning("%s: %d further include warnings suppressed", src_uri, suppressed)

    def on_serve(self, server, *, config, builder):
        """Rebuild when anything under the containment root changes.

        Watching the root rather than the targets a build happened to touch is
        what containment buys: a target that does not exist yet has no path to
        watch, and an unresolved dependency reports the directive as written
        rather than a path relative to the root, so it cannot be joined back
        onto one. Every target, present or not, lies under the root.
        """
        if self._include_root:
            server.watch(self._include_root)
        return server
