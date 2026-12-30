# mkdocs-carve guide

## Background

A [MkDocs](https://www.mkdocs.org/) plugin that renders
[Carve](https://github.com/markup-carve) (`.crv`) source files as
documentation pages, converting them to HTML with the
[carve-py](https://github.com/markup-carve/carve-py) engine. Carve pages
are wrapped by your active MkDocs theme exactly like Markdown pages, and they
coexist with `.md` pages in the same `docs/` tree.

## Usage

The plugin requires MkDocs 1.6 or later. Enable it in `mkdocs.yml`:

```yaml
site_name: My Site
plugins:
  - carve
```

Then write pages with a `.crv` extension under `docs/` and
reference them in `nav` by their source path:

```yaml
nav:
  - Home: index.crv
  - About: about.crv
  - Guide:
      - Introduction: guide/intro.crv
  - Changelog: changelog.md   # plain Markdown still works
```

A Carve page, `docs/index.crv`:

```
= Carve in MkDocs

This homepage is written in *Carve* (note: `*bold*` is strong,
`/italic/` is emphasis in Carve).

- lists
- `inline code`
- [links](https://example.com)

|= feature |= works |
| tables   | yes    |
```

## Configuration

| Option       | Type                | Default                  | Description |
|--------------|---------------------|--------------------------|-------------|
| `extensions` | list of names or `{name: options}` | `["heading_permalinks"]` | Carve 0.2 standard extensions enabled for every Carve page, each with its standard renderer and optionally with its options. A 0.1 name is read as its 0.2 counterpart. Set to `[]` to use the core renderer only. See [Extensions](#extensions). |
| `raw_html`   | bool                | `false`                  | Emit `=html` blocks and spans verbatim. Carve 0.2 escapes them by default; turn it on only when the site's own authors write every page. |
| `heading_shift` | `0` to `5`       | `0`                      | Move every heading down by this many levels, for a theme that writes the page's `<h1>` itself. Replaces the 0.1 `heading-level-shift` extension. |
| `lint`       | bool                | `false`                  | Report lint findings on Carve pages as build warnings, so `mkdocs build --strict` fails on them. See [Lint](#lint). |
| `lint_rules` | mapping of rule id to `on`/`off`, or a list of rule ids | *(none)* | Turn single lint rules on or off. A list turns each named rule on. With carve-lang 0.2.3 or later, style rules are off unless listed here. See [Lint rules](#lint-rules). |
| `emoji`      | `none` \| `unicode` \| `twemoji` | `none` | Resolve `:smile:` and friends through the emoji database your Markdown pages already use. See [Symbols and emoji](#symbols-and-emoji). |
| `symbols`    | mapping, or a path  | *(none)*                 | Your own `:name:` symbols, written inline or kept in a JSON file whose path is given here. **Values are emitted raw** - see the warning below. |
| `includes`   | bool                | `false`                  | Expand `{{ path }}` includes for file-backed pages. Off leaves a directive literal. See [Includes](#includes). |
| `include_root` | absolute path     | `docs_dir`               | The containment root includes resolve within. Must be absolute; a relative value is refused, not resolved. |

### Extensions

`extensions` takes the engine's 0.2 standard extension names:

```yaml
plugins:
  - carve:
      extensions:
        - carve.details
        - carve.mathBlock
        - carve.listTable
        - carve.fencedRender.mermaid
```

The names this plugin also accepts from 0.1 map to them, in either spelling
(`math_block` or `math-block`):

| 0.1 name | 0.2 extension |
|---|---|
| `details` | `carve.details` |
| `spoiler` | `carve.spoiler`, `carve.spoilerBlock` |
| `tabs` | `carve.tabs` |
| `code-group` | `carve.codeGroup` |
| `code-callouts` | `carve.codeCallouts` |
| `list-table` | `carve.listTable` |
| `math-block` | `carve.mathBlock` |
| `fenced-render` | `carve.fencedRender.mermaid` |
| `fenced-render-<word>` | `carve.fencedRender.<word>` (`abc`, `chart`, `d2`, `graphviz`, `plantuml`, `vega-lite`, `wavedrom`); `graphviz` also claims `dot` and `plantuml` also `puml`, as in 0.1 |
| `semantic-span` | `carve.semanticSpan` |
| `smart-quotes` | `carve.smartQuotes` |
| `color-swatch` | `carve.colorSwatch` |
| `wikilinks` | `carve.wiki` |
| `citations` | `carve.references` |
| `glossary` | `carve.glossary` |
| `index` | `carve.index` |
| `img-fence` | `carve.imgFence.img`, `carve.imgFence.image` |
| `tab-normalize` | `carve.tabNormalize` |
| `heading-permalinks` | `carve.headingPermalinks` |
| `heading-numbers` | `carve.headingNumbers` |
| `heading-reference` | `carve.headingReference` |
| `table-of-contents` | `carve.toc` (a table at the top of the page) |
| `toc` | `carve.tocPlacement` (a table where a `::: toc` block stands) |
| `external-links` | `carve.externalLinks` |
| `autolink` | `carve.autolink` |
| `link-policy` | `carve.linkPolicy` |

An unknown name is a configuration error. So is `carve.tab`: list
`carve.tabs`, which renders the single tabs too.

The extensions reach the page render, the include path and the lint pass. In an
included file, an extension only claims its construct when the including page
uses that extension too ([carve-rs#4481](https://github.com/markup-carve/carve-rs/issues/4481)).

### Extension options

An entry can also be a mapping from an extension name to its options, the same
shape `markdown_extensions` uses:

```yaml
plugins:
  - carve:
      extensions:
        - heading_permalinks
        - wikilinks:
            css_class: wiki
            new_window: true
        - smart_quotes:
            locale: de
```

The options reach the engine as written, in snake case or camel case. An
unknown option, or a value of the wrong type, is a configuration error when the
build starts, and the error names the option. The lint pass receives the names
only.

### Lint

Carve's linter reports constructs that parse and render, but not the way the
author meant: a block attribute that attaches to nothing, a reference link with
no definition, a duplicate footnote. Turn it on to see those as build warnings:

```yaml
plugins:
  - carve:
      lint: true
```

```
WARNING -  mkdocs_carve: guide/intro.crv:3:1: unattached-block-attribute: This block attribute reaches no block: ...
```

Each warning names the page, line, column and rule id. `mkdocs build --strict`
treats them like any other warning and fails the build. Without `includes`,
every `{{ path }}` directive is reported as `include-no-resolver`.

With `includes: true` as well, the linter follows the includes and checks every
included Carve file too. A finding inside one names the page and the included
file. The Carve 0.2 diagnostic carries no include chain, so the 0.1
"(included at ...)" suffix is gone:

```
WARNING -  mkdocs_carve: page.crv: parts/frag.crv:3:1: unattached-block-attribute: ...
```

An include that cannot be expanded is reported once, by the include warning
described under [Includes](#includes), not again by the linter.

#### Lint rules

`lint_rules` turns single rules on or off. The value is a map of rule ids, each
set to `on` or `off`. A list of rule ids is shorthand for turning
each one on.

```yaml
plugins:
  - carve:
      lint: true
      lint_rules:
        heading-marker-mixed: on
        thematic-break-spelling: on
        unattached-block-attribute: off
```

Since carve-lang 0.2.3 the style rules are opt-in: `block-opener-overindented`,
`fence-closer-indented`, `figure-group-single-panel`, `heading-marker-mixed`,
`list-item-block-overindented`, `plus-attach`, `slash-emphasis-across-lines` and
`table-column-arity` stay silent unless listed here. So do some spelling rules,
such as `thematic-break-spelling` for a line of `---`, which is text in Carve 0.2
(write `***` for a thematic break). `carve fmt` from the Carve CLI rewrites those
spellings. On an older engine some style rules, such as `heading-marker-mixed`,
are on by default; set them to `off` to match.

`off` also works for findings of the parser, which the engine reports whether or
not the linter runs. Examples are `include-no-resolver`, `duplicate-id`,
`unclosed-code-fence` and the include warnings described under
[Includes](#includes). These findings are on by default. Past 100 include
warnings on a page, one line gives the number of further ones; with `includes`
off, this needs carve-lang 0.2.4 or later. With `includes` on, that line names no
rule and is still reported.

The setting only takes effect with `lint: true`. A bare `on` or `off` in
`mkdocs.yml` reads as a YAML boolean, and the plugin accepts it as either. An
unknown rule id or any other value stops the build with a configuration error:

```
ERROR   -  Config value 'plugins': Plugin 'carve' option 'lint_rules': unknown rule no-such-rule
```


### Highlighting Carve code blocks

To highlight `carve` fences in your Markdown pages, install
[pygments-carve](https://github.com/markup-carve/pygments-carve). Pygments picks
the lexer up on its own, so no configuration is needed:

```bash
pip install pygments-carve
```

### Symbols and emoji

Carve parses `:name:` as a symbol in its core - no extension needed - but what a
name renders as is a render option. Without a map, `:smile:` renders as the text
`:smile:`.

`emoji` turns on a name table. The names are not bundled with this plugin: they
come from `pymdownx.emoji`, which is the same database your site's Markdown
pages resolve `:smile:` through (Material for MkDocs enables it by default). One
source means a `:smile:` in `page.md` and a `:smile:` in `page.crv` cannot drift
apart. If your site configures its own `emoji_index` under `markdown_extensions`
- Material for MkDocs does - that index is used instead, together with the
`options` it is configured with, so a custom icon set resolves on both page
types.

```yaml
plugins:
  - carve:
      emoji: unicode    # the character itself
      # emoji: twemoji  # the <img class="twemoji"> a Markdown page gets
```

`unicode` needs no network and inherits the page font, which on some platforms
has no color emoji face. `twemoji` emits the same element and the same class a
Markdown page gets, so the theme's sizing applies and the two page types look
identical. Install `pymdown-extensions` if your theme does not already pull it
in; a mode other than `none` without it is a configuration error, not a silent
fallback.

`symbols` adds your own entries, layered on top of the emoji table so you can
override one or add something that is not an emoji at all:

```yaml
plugins:
  - carve:
      symbols:
        crv: '<abbr title="Carve">CRV</abbr>'
        rarr: "&rarr;"
```

A long map buries the rest of `mkdocs.yml`, so it can live in a JSON file
instead. The path is resolved relative to `mkdocs.yml`:

```yaml
plugins:
  - carve:
      symbols: symbols.json
```

```json
{
  "crv": "<abbr title=\"Carve\">CRV</abbr>",
  "rarr": "&rarr;"
}
```

The `:name:` match carries a word-boundary guard, so ordinary punctuation is
left alone. With `smile` mapped:

```
A :smile: here     ->  substituted
(:smile:)          ->  substituted
a:smile:b          ->  left literal
3:smile:4          ->  left literal
`:smile:`          ->  left literal (a code span)
ratio 3:4, 12:30   ->  left literal
```

#### The map is trusted input, and it is emitted raw

A mapped value is inserted into the output **without escaping** - the same trust
class as a build-time renderer callback. `symbols: {logo: "<img src='/l.svg'>"}`
emits a real `<img>` element. That is deliberate: processor configuration is
trusted, and it is what makes the `twemoji` mode possible at all.

It is safe only because of where the map can come from. This plugin resolves it
once, in `on_config`, from exactly two places: `mkdocs.yml` itself, and a JSON
file whose path is written in `mkdocs.yml`. No page has been read at that point,
so no page can contribute a value.

**Never build a symbols map out of untrusted or user-supplied input.** Do not
generate the JSON file from page content, from front matter, from a form
submission, or from anything a contributor can influence without review. If a
value can reach the map from outside your own repository, it can put arbitrary
HTML on every page of your site.

### Includes

A Carve page can pull another file in with `{{ path }}`. The plugin leaves that
literal until a site asks for it:

```yaml
plugins:
  - carve:
      includes: true
```

Paths resolve relative to the file that wrote them, and nothing resolves outside
the containment root. The root is `docs_dir` unless `include_root` names another
one, and an include that would leave it is not expanded.

`include_root` must be an **absolute** path. A relative one is refused rather
than resolved (C2-N-014), because every way of resolving it ends at the directory the build
happened to run from, which is not a root anyone chose. Absolutize it yourself if
you need to - in `mkdocs.yml` that means writing the path out, or setting the
value from your own build script.

```yaml
plugins:
  - carve:
      includes: true
      include_root: /srv/shared/fragments
```

A target that cannot be read is reported as a build warning naming the page and
the cause, and the directive is left as written: `include-not-found`,
`include-outside-root`, `include-cycle` and the other codes of Carve 0.2
(C2-N-061). A directive inside a sentence is text in 0.2 and is never expanded
(C2-N-002).

Select a named region with `@region`. Add `@code:python` when the target is
source code. For example, `index.crv` can contain:

```text
{{ src/example.py @region:demo @code:python }}
{{ parts/intro.crv @region:summary }}
```

Mark the Python region with whole-line `#region demo` and `#endregion` lines.
Mark the Carve region with `%% #region summary` and `%% #endregion` lines.
The marker lines and text outside the region stay out of the page. A missing
or malformed region logs `include-region-invalid`; a file with invalid UTF-8
logs `include-non-text`. Both are build warnings. This plugin renders HTML and
does not format Carve source, so `align_tables` does not apply.

A CSV or TSV file becomes a table when a `{table}` line stands above a code
include of it. `@rows` selects records
and `@cols` picks columns by header name, in the order given:

```text
{table}
{{ plans.csv @code:csv @rows:2-4 @cols:"Price,Plan" }}
```

The header always comes from the top of the file, and `@rows` counts the
header as record 1.

Under `mkdocs serve`, a change anywhere under the containment root triggers a
rebuild, including a fragment that did not exist yet.

With includes on, a `--dirty` build renders every Carve page again, since an
unchanged page can include a changed file.

Fragments living under `docs_dir` are still pages in their own right, since this
plugin claims every `.crv` file. Keep them out of the built site with MkDocs'
own [`exclude_docs`](https://www.mkdocs.org/user-guide/configuration/#exclude_docs),
or put them under an `include_root` outside `docs_dir`.

## How it works

* **`on_files`** promotes each `.crv` file to a documentation page
  and recomputes its destination path and URL using the *same* rules MkDocs
  applies to Markdown (driven by the file stem and `use_directory_urls`). This
  handles `index` pages, `README` files, nested folders, and both
  `use_directory_urls: true` and `false` modes without hand-rolled path logic.
* Two files that would be written to the same place, such as `topic.md` and
  `topic.crv`, stop the build with an error naming both. Where the file system
  ignores case, as on Windows and usually on macOS, `Topic.crv` and `topic.md`
  are such a pair too. A `README` next to an `index` is left out with a warning
  instead, as MkDocs does for Markdown files.
  `mkdocs serve` also builds the pages under `draft_docs`: a draft that shares its
  place with another page does not stop the preview, and a warning names the files,
  of which only one is shown.
* The Carve file keeps its original `.crv` `src_uri`, so `nav`
  entries that reference `.crv` paths resolve without translation.
* **`on_page_markdown`** converts the Carve source to an HTML fragment. The
  Markdown step is skipped for a Carve page, so the theme template receives the
  engine's HTML unchanged.
* The page title and the theme's table of contents come from the Carve headings,
  as they do from Markdown headings: a page that opens with a first-level
  heading takes its title from it unless `nav` or the frontmatter names one, and
  the `toc_depth` of the `toc` Markdown extension limits the table.
* Links and images resolve as they do on a Markdown page: write the path of the
  source file, such as `[About](../about.crv)`, and the page gets the URL MkDocs
  built for it. A target that does not exist is reported under MkDocs'
  own `validation` settings, so it can fail a strict build.
  A link in an included fragment resolves from the page that includes it. URLs in
  raw HTML and in `symbols` stay as written, unless a Carve link on the same page
  has the same URL.
* YAML frontmatter between `---` lines is page metadata, as on a Markdown page.
  A leading `Key: value` line without them is ordinary text in Carve and stays on
  the page.
