# Changelog

Notable changes to the `mkdocs-carve` plugin.

Rendering is done by the Carve engine (`carve-lang`), so an engine change can
alter output with no plugin diff. Engine bumps therefore get an entry of their
own.

## Unreleased

## 0.2.4 - 2026-12-31

Carve pages keep the engine's HTML unchanged, and their links, images, titles and table of contents work as on Markdown pages.

### Breaking

- Links and images on Carve pages are paths between source files now, as on Markdown pages. In `docs/about.crv` write `img/logo.png`; the built path `../img/logo.png`, which worked before, is reported as not found (#79, #80).
- Links that are not found follow the site's `validation` settings, so a `--strict` build can fail on them. Fix the link, or lower `validation` in `mkdocs.yml` (#80).
- Two pages that would be written to the same file, such as `topic.md` and `topic.crv`, stop the build. Rename one, or leave it out with `exclude_docs`. A `README` next to an `index` is left out with a warning, which fails a `--strict` build (#81, #84).
- Page metadata needs `---` lines around it. A bare `title: X` line at the top of a Carve page is text now (#78).
- Markdown that another plugin or a hook adds to a Carve page after the conversion is no longer rendered. Add HTML there instead (#78).

### Fixes

- Links to other source files and images next to a page point at the built files, with and without directory URLs (#79).
- Markdown no longer runs over the converted page: a first line such as `Note: keep me`, tabs, fences inside code blocks and image text stay as written (#78).
- `lint_rules` keeps accepting parser findings such as `include-no-resolver` with carve-lang 0.2.4, which refuses them in its own `rules` option (#85).
- A refused `extensions`, `symbols`, `emoji`, `include_root` or `heading_shift` setting ends the build with its message instead of a Python traceback (#85).
- Lint positions inside included files are right behind a byte order mark and with Windows line endings, and pages with thousands of findings lint much faster (#76).
- The count of further include warnings covers include warnings only, and lint reports it with includes off as well (from carve-lang 0.2.4) (#76, #85).
- A `#` in a file name no longer cuts off the page URL, and a `--dirty` build with includes picks up changed fragments (#75).
- Emoji from a configured index such as gemoji keep their joiners, so `:rainbow_flag:` is one character (#77).
- The package requires MkDocs 1.6. A site with a Carve page never built on 1.5 (#82).

### Improvements

- With carve-lang 0.2.4, `lint` reports a Markdown `|---|` line in a table, which fails a `--strict` build. Mark the header cells with `|=` and delete the line (#86).
- The page title and the theme's table of contents come from the Carve headings, and `toc_depth` applies (#78).
- `mkdocs serve` warns when a draft shares its output file with another page (#84).

## 0.2.3 - 2026-12-19

MkDocs sites can now build with carve-lang 0.2.3, and a new `lint_rules` setting turns single lint rules on or off.

### Improvements

- New `lint_rules` setting: a map of rule id to `on` or `off`, or a list of rule ids to turn on. With `lint` on, a rule set to `off` also drops its include warnings. An unknown rule id stops the build with a configuration error (#73).
- Tested against carve-lang 0.2.3; the floor stays at 0.2.1. carve-lang 0.2.3 turns the eight style rules off by default, so `heading-marker-mixed` and the others no longer fail a `--strict` build unless `lint_rules` turns them on (#72).

## 0.2.2 - 2026-12-14

### Fixes

- Requires carve-lang 0.2.1. carve-lang 0.3.0 was withdrawn from PyPI and republished as 0.2.1 with the same contents, so installs that asked for 0.3.0 could not resolve. (#70)

## 0.2.1 - 2026-12-12

MkDocs pages render through the carve-lang 0.3.0 Python binding (republished as 0.2.1), which embeds
Carve 0.2.1 and reads AST 3.0 (#68).

### Fixes

- `<=>` stays text, and the six new long-arrow spellings render as arrows (#68).


## 0.2.0 - 2026-12-04

### Breaking

- Carve 0.2 changes page HTML and lint behavior; run `carve upgrade` on 0.1
  pages and review generated HTML you rely on (#46, #47).
- Raw HTML is escaped by default; set `raw_html` to emit it verbatim (#46).
- The 0.1 `heading-level-shift` extension is removed. Use the `heading_shift`
  setting (0 to 5); invalid values are rejected (#61, #63).
- Include warnings now name their cause (`include-not-found`,
  `include-outside-root`, ...) instead of `include-unresolved`. Lint warnings
  for included files drop the "(included at ...)" suffix; without `includes`,
  lint reports each directive as `include-no-resolver` (#46).

### Improvements

- `extensions` takes the 0.2 standard names (`carve.details`,
  `carve.mathBlock`, `carve.toc`, ...) and maps 0.1 names to them. The
  `fenced-render-graphviz` preset also claims `dot` fences, `plantuml` claims
  `puml`, and `toc` places a table at `::: toc`. Extensions reach page render,
  included pages and lint. `heading_permalinks` remains the default, with
  configured options such as `symbol` applied again (#50, #51, #52, #53, #54).

## 0.1.6 - 2026-11-12

MkDocs sites can now build with carve-lang 0.1.13; the supported engine range is unchanged.

### Improvements

- Tested against carve-lang 0.1.13; the floor stays at 0.1.11 (#44). With 0.1.13, braced cell alignment (`|={>}`) renders aligned header cells, and a `{table}` line above a CSV or TSV code include renders it as a table with `@rows` and `@cols` selection.
- With `lint` on and carve-lang 0.1.13, a `---` break logs `thematic-break-spelling` (write `***`) and a glued `|=>` logs `deprecated-cell-alignment` (write `|={>}`), so `mkdocs build --strict` can start failing after the upgrade (#44).

**Full Changelog**: https://github.com/markup-carve/mkdocs-carve/compare/0.1.5...0.1.6

## 0.1.5 - 2026-10-26

MkDocs sites now render with carve-py 0.1.12, and region includes work in every supported install.

### Fixes

- Region includes and `include-non-text` are available in every install: the minimum carve-lang is now 0.1.11 (#38).

### Improvements

- Carve task lists accept the progress, blocked, and open alias states through the current engine (#39).

**Full Changelog**: https://github.com/markup-carve/mkdocs-carve/compare/0.1.4...0.1.5

## 0.1.4 - 2026-10-23

- With `lint` and `includes` both on, the linter also checks every included
  Carve file. A finding there names the page, the included file and the
  include site. markup-carve/mkdocs-carve#34
- The declared engine floor rises from `carve-lang` 0.1.1 to 0.1.10, the first
  release whose linter follows includes. CI measures 0.1.10.
  markup-carve/mkdocs-carve#34

## 0.1.3 - 2026-10-23

- New `lint` option reports Carve lint findings as build warnings naming the
  page, line, column and rule id, so `mkdocs build --strict` fails on them. Off
  by default. markup-carve/mkdocs-carve#32
- `extensions` entries can carry options, written as `{name: {option: value}}`
  like `markdown_extensions`. An unknown extension or option is now a
  configuration error when the build starts rather than a failure on the first
  page that uses it. markup-carve/mkdocs-carve#32
- The engine CI measures moves from `carve-lang` 0.1.7 to 0.1.9.
  markup-carve/mkdocs-carve#32

## 0.1.2 - 2026-10-08

- The engine CI measures moves from `carve-lang` 0.1.4 to 0.1.7, so a run here
  measures what PyPI serves rather than an engine three releases behind it. Four
  renderings change with it, each visible on a built page: a cross-reference
  whose target differs only in case stays literal text rather than resolving; a
  named container whose metadata slot is not separated by a space opens the
  container rather than rendering its opener as prose; explicit table body
  counts are consumed into one `<tbody>` per count instead of leaking into the
  page as a `body-rows` attribute on `<table>`; and a fence that is a
  description body's own block gives an empty payload no content.
  markup-carve/mkdocs-carve#26
- `tests/test_rendering_rulings.py` holds the engine to those four by direction
  rather than by a golden. Nothing in the suite could see a rendering change
  before, so the daily unconstrained run in `scheduled.yml` stayed green through
  three engine releases while all four shapes rendered differently.
  markup-carve/mkdocs-carve#26

The declared floor stays at `carve-lang>=0.1.1`. It is a claim about the oldest
engine the plugin works with, and 0.1.4 still passes every other test; moving it
is a separate decision from the pin above.

## 0.1.1 - 2026-09-21

- Expand `{{ path }}` includes for file-backed pages, contained to a root, via
  new `includes` and `include_root` config keys. Off by default; a directive
  stays literal until a site asks. Needs `carve-lang` 0.1.4 or newer, above the
  declared floor: `includes: true` on an older engine is a configuration error
  rather than a silent no-op. markup-carve/mkdocs-carve#17

## 0.1.0 - 2026-08-27

- Render `.crv` pages as MkDocs documentation pages, alongside Markdown.
- Enable Carve extensions per site through the plugin's `extensions` config key,
  defaulting to `["heading_permalinks"]`.
- Depend on the released `carve-lang` from PyPI instead of a git revision.
  Installing no longer builds the engine from source, so no Rust toolchain is
  needed - and this package can be published at all, which a direct-URL
  dependency prevented.
- Forward a symbol map to the engine, so `:smile:` need not render as literal
  text. New `emoji` (`none`/`unicode`/`twemoji`, read from the emoji database
  the site's Markdown pages already use) and `symbols` (an inline mapping, or a
  path to a JSON file) config keys. Mapped values are emitted RAW, so the map is
  read only from `mkdocs.yml` and a JSON path named there - never from page
  content. markup-carve/mkdocs-carve#8
- Report when the engine floor can be raised: a probe that stays quiet while the
  newest published engine is vulnerable and fails the day a patched one appears.
- Raise the engine floor to `carve-lang>=0.1.1`. 0.1.0 renders
  `srcset="safe.png 1x, javascript:alert(1) 2x"` unsanitized (Carve 0.1.3's
  list-valued URL attribute defect); 0.1.1 carries the fix, which is what the
  probe above reported.
- Bound the engine dependency at `carve-lang>=0.1.1,<0.2.0`. Release gates are
  pinned to current `carve-lang` 0.1.2, while 0.1.1 remains a valid supported
  floor. On the engine's own
  0.x scheme `0.1` is the major, so the previous open range admitted breaking
  releases by the engine's own rules. markup-carve/mkdocs-carve#10
