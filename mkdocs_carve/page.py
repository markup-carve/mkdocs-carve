"""Hand a rendered Carve page to MkDocs without a Markdown pass.

MkDocs reads metadata off a page before any plugin sees it, and converts what
``on_page_markdown`` returns with Python-Markdown. Both steps read Markdown
syntax, so both would change a Carve page. ``read_source`` stands in for the
first and ``render`` for the second.
"""

from __future__ import annotations

import html
import logging
import re
from html.parser import HTMLParser
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Set, Tuple

from markdown.extensions.toc import nest_toc_tokens
from mkdocs.structure.pages import _RelativePathTreeprocessor
from mkdocs.structure.toc import get_toc
from mkdocs.utils import meta

_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")

#: The attribute that names another file, per element.
_URL_ATTRIBUTES = {"a": "href", "img": "src"}
_ATTRIBUTE = r""" [^\s=>"']+(?:="[^"]*")?"""
#: What precedes the URL in a tag the way the engine writes one. Raw HTML in any
#: other notation does not match and stays as written.
_BEFORE_URL = {
    tag: re.compile(rf'<{tag}(?:(?! {name}=){_ATTRIBUTE})* {name}="(?=[^"]*"(?:{_ATTRIBUTE})*>)')
    for tag, name in _URL_ATTRIBUTES.items()
}


def read_source(page: Any, config: Any) -> None:
    """Stand in for ``Page.read_source``: only YAML frontmatter is metadata.

    MkDocs also takes a leading run of ``Key: value`` lines, which is text in
    Carve. The frontmatter waits in ``carve_head`` until the engine gets the
    page, so other plugins see the text alone, as on a Markdown page.
    """
    source = config.plugins.on_page_read_source(page=page, config=config)
    if source is None:
        source = getattr(page.file, "content_string", None)
    if source is None:
        # MkDocs 1.5 has no `content_string`.
        with open(page.file.abs_src_path, encoding="utf-8-sig") as handle:
            source = handle.read()
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    body, data = meta.get_data(source)
    head = source[: len(source) - len(body)]
    if not head.startswith("---"):
        body, data, head = source, {}, ""
    # MkDocs also closes YAML with `...`, which leaves a Carve block open.
    block = head.rstrip()
    if block.endswith("\n..."):
        head = block[:-3] + "---" + head[len(block) :]
    page.markdown, page.meta, page.carve_head = body, data, head


def outline_of(tree: Any) -> Tuple[Set[str], Set[str]]:
    """The heading ids and the link and image destinations in a Carve tree."""
    ids: Set[str] = set()
    urls: Set[str] = set()
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            if node.get("type") == "heading":
                ids.add((node.get("attrs") or {}).get("id") or node.get("generatedId") or "")
            elif node.get("type") in ("link", "image"):
                urls.add(node.get("href") or node.get("src") or "")
            stack.extend(v for v in node.values() if isinstance(v, (dict, list)))
    return ids - {""}, urls - {""}


class _Outline(HTMLParser):
    """Collects the headings, title, anchors and file links of a fragment.

    Only a heading or destination the Carve tree knows counts, so one inside
    raw HTML stays out, as it does on a Markdown page.
    """

    def __init__(self, ids: Set[str], urls: Set[str], title_tag: str) -> None:
        super().__init__()
        self.anchors: Set[str] = set()
        self.headings: List[Dict[str, Any]] = []
        self.title: Optional[str] = None
        #: Line, column, start tag and URL of each link and image.
        self.links: List[Tuple[int, int, str, str]] = []
        self._ids = ids
        self._urls = urls
        self._title_tag = title_tag
        self._section: Optional[str] = None
        self._heading: Optional[Dict[str, Any]] = None
        self._text: List[str] = []
        self._skipped = ""
        self._depth = 0
        self._leading = True

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if values.get("id"):
            self.anchors.add(values["id"])
        if tag == "a" and values.get("name"):
            self.anchors.add(values["name"])
        if tag in _URL_ATTRIBUTES:
            url = values.get(_URL_ATTRIBUTES[tag])
            if url in self._urls:
                self.links.append((*self.getpos(), self.get_starttag_text() or "", url))
        if self._skipped:
            self._depth += tag == self._skipped
        elif self._heading is not None:
            self._inline(tag, values, self._heading["id"])
        elif tag in _HEADINGS:
            self._open_heading(tag, values.get("id") or self._section)
        elif tag == "section":
            self._section = values.get("id")
        elif tag == "nav" and "class" in values and "aria-label" in values:
            self._skip(tag)
        else:
            self._leading = False

    def _open_heading(self, tag: str, identifier: Optional[str]) -> None:
        self._section = None
        if identifier in self._ids:
            self._heading = {"level": int(tag[1]), "id": identifier}
        else:
            self._leading = False

    def _inline(self, tag: str, values: Dict[str, Optional[str]], identifier: str) -> None:
        """Keep a heading's words and leave out what the engine put beside them."""
        # The engine labels its permalink; an author's link to the heading has no label.
        permalink = values.get("href") == f"#{identifier}" and "aria-label" in values
        if tag == "a" and (permalink or values.get("role") == "doc-noteref"):
            self._skip(tag)
        elif tag == "span" and values.get("class") == "section-number":
            self._skip(tag)
        elif tag == "img":
            self._text.append(values.get("alt") or "")
        elif tag == "br":
            self._text.append(" ")

    def _skip(self, tag: str) -> None:
        self._skipped, self._depth = tag, 1

    def handle_endtag(self, tag):
        if self._skipped:
            self._depth -= tag == self._skipped
            if not self._depth:
                self._skipped = ""
        elif self._heading is not None and tag == f"h{self._heading['level']}":
            name = html.escape(" ".join("".join(self._text).split()), quote=False)
            if self._leading and tag == self._title_tag:
                self.title = name
            self._leading = False
            self.headings.append({**self._heading, "name": name})
            self._heading, self._text = None, []

    def handle_data(self, data):
        if self._heading is not None and not self._skipped:
            self._text.append(data)


def _toc_levels(config: Any) -> range:
    """The heading levels the site's ``toc_depth`` keeps in the theme's table."""
    depth = ((config.get("mdx_configs") or {}).get("toc") or {}).get("toc_depth", 6)
    first, _, last = str(depth).rpartition("-")
    return range(int(first or 1), int(last) + 1)


def _resolve_links(
    content: str, links: List[Tuple[int, int, str, str]], resolver: Any
) -> str:
    """``content`` with each source-relative URL replaced by the page's output URL.

    ``resolver`` is the one MkDocs runs on a Markdown page, so a broken link is
    reported in the same words.
    """
    if not links:
        return content
    lines = content.split("\n")
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    parts: List[str] = []
    end = 0
    for line_number, column, tag, url in links:
        try:
            resolved = resolver.path_to_url(url)
        except ValueError:  # not a URL, such as `http://[x`
            continue
        if resolved == url:
            continue
        before = _BEFORE_URL["img" if tag.startswith("<img") else "a"].match(tag)
        if before is None:
            continue
        start = starts[line_number - 1] + column + before.end()
        parts += [content[end:start], html.escape(resolved)]
        end = start + tag.index('"', before.end()) - before.end()
    return "".join(parts) + content[end:]


def _at_most_info(config: Any) -> Any:
    """The settings the resolver reads, with no message above the info level."""
    links = config.validation.links
    names = ("not_found", "absolute_links", "unrecognized_links")
    levels = {name: min(getattr(links, name), logging.INFO) for name in names}
    return SimpleNamespace(
        use_directory_urls=config.use_directory_urls,
        validation=SimpleNamespace(links=SimpleNamespace(**levels)),
    )


def render(
    page: Any, shift: int, ids: Set[str], urls: Set[str], config: Any, files: Any
) -> None:
    """Stand in for ``Page.render``: the content is the HTML it already has."""
    outline = _Outline(ids, urls, f"h{1 + shift}")
    outline.feed(page.markdown)
    outline.close()
    resolver = _RelativePathTreeprocessor(page.file, files, _at_most_info(config))
    page.content = _resolve_links(page.markdown, outline.links, resolver)
    levels = _toc_levels(config)
    page.toc = get_toc(nest_toc_tokens([h for h in outline.headings if h["level"] in levels]))
    page._title_from_render = outline.title
    page.present_anchor_ids = outline.anchors
