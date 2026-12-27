"""Hand a rendered Carve page to MkDocs without a Markdown pass.

MkDocs reads metadata off a page before any plugin sees it, and converts what
``on_page_markdown`` returns with Python-Markdown. Both steps read Markdown
syntax, so both would change a Carve page. ``original_source`` undoes the
first and ``render`` stands in for the second.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Set, Tuple

from markdown.extensions.toc import nest_toc_tokens
from mkdocs.structure.pages import _RelativePathTreeprocessor
from mkdocs.structure.toc import get_toc
from mkdocs.utils import meta

_HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")

#: The attribute that names another file, per element.
_URL_ATTRIBUTES = {
    "a": ("href", re.compile(r'(?<=\shref=")[^"]*')),
    "img": ("src", re.compile(r'(?<=\ssrc=")[^"]*')),
}


def _read(file: Any) -> Optional[str]:
    """The text of ``file``, decoded the way MkDocs reads a page."""
    content = getattr(file, "content_string", None)
    if content is None and getattr(file, "abs_src_path", None):
        # MkDocs 1.5 has no `content_string`.
        with open(file.abs_src_path, encoding="utf-8-sig") as handle:
            content = handle.read()
    return content


def _newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def original_source(page: Any, markdown: str) -> str:
    """``markdown`` with the leading lines MkDocs took off the page put back.

    MkDocs strips YAML frontmatter, a leading run of ``Key: value`` lines and
    leading blank lines. Carve reads all three itself. The lines go in front of
    ``markdown``, so an edit another plugin made to the page is kept. A page
    whose source came from another plugin is left alone.
    """
    try:
        source = _read(page.file)
    except (OSError, ValueError):  # only a plugin can have read such a page
        return markdown
    if source is None:
        return markdown
    body, data = meta.get_data(source)
    if getattr(page, "markdown", None) != body:
        return markdown
    source = _newlines(source)
    prefix = source[: len(source) - len(_newlines(body))]
    if prefix.startswith("---"):
        # MkDocs also closes YAML with `...`, which leaves a Carve block open.
        block = prefix.rstrip()
        if block.endswith("\n..."):
            prefix = block[:-3] + "---" + prefix[len(block) :]
    else:
        for key, value in data.items():
            if page.meta.get(key) == value:
                del page.meta[key]
    return prefix + markdown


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

    def __init__(self, ids: Set[str], urls: Set[str]) -> None:
        super().__init__()
        self.anchors: Set[str] = set()
        self.headings: List[Dict[str, Any]] = []
        self.title: Optional[str] = None
        #: Line, column, start tag and URL of each link and image.
        self.links: List[Tuple[int, int, str, str]] = []
        self._ids = ids
        self._urls = urls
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
            url = values.get(_URL_ATTRIBUTES[tag][0])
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
        elif tag == "nav" and values.get("class") == "toc":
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
        permalink = values.get("href") == f"#{identifier}"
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
            if self._leading and tag == "h1":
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
    reported in the same words and under the same ``validation`` settings.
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
        pattern = _URL_ATTRIBUTES["a" if tag[1] in "aA" else "img"][1]
        start = starts[line_number - 1] + column
        value = html.escape(resolved)
        parts += [content[end:start], pattern.sub(lambda _: value, tag, count=1)]
        end = start + len(tag)
    return "".join(parts) + content[end:]


def render(page: Any, ids: Set[str], urls: Set[str], config: Any, files: Any) -> None:
    """Stand in for ``Page.render``: the content is the HTML it already has."""
    outline = _Outline(ids, urls)
    outline.feed(page.markdown)
    outline.close()
    resolver = _RelativePathTreeprocessor(page.file, files, config)
    page.content = _resolve_links(page.markdown, outline.links, resolver)
    page.links_to_anchors = getattr(resolver, "links_to_anchors", None)
    levels = _toc_levels(config)
    page.toc = get_toc(nest_toc_tokens([h for h in outline.headings if h["level"] in levels]))
    page._title_from_render = outline.title
    page.present_anchor_ids = outline.anchors
