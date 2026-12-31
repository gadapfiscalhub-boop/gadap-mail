from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from urllib.parse import urlparse

_ALLOWED_TAGS: frozenset[str] = frozenset(
    {
        "p",
        "br",
        "div",
        "span",
        "a",
        "strong",
        "b",
        "em",
        "i",
        "u",
        "s",
        "ul",
        "ol",
        "li",
        "blockquote",
        "pre",
        "code",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
        "hr",
    }
)
_VOID_TAGS: frozenset[str] = frozenset({"br", "hr"})
_DROP_CONTENT_TAGS: frozenset[str] = frozenset(
    {"script", "style", "iframe", "object", "embed", "form", "svg", "math", "noscript", "head"}
)
_ALLOWED_LINK_SCHEMES: frozenset[str] = frozenset({"http", "https", "mailto"})


def _is_safe_url(value: str) -> bool:
    stripped = value.strip()
    if not stripped:
        return False
    # Remove caracteres de controle/espaços ocultos usados em bypasses de javascript:
    compact = re.sub(r"[\x00-\x20\s]+", "", stripped).lower()
    if compact.startswith(("javascript:", "vbscript:", "data:")):
        return False
    parsed = urlparse(stripped)
    if not parsed.scheme:
        return stripped.startswith(("#", "/"))
    return parsed.scheme.lower() in _ALLOWED_LINK_SCHEMES


class _EmailHTMLSanitizer(HTMLParser):
    """Sanitizador HTML estrito em Python puro (allowlist sem execução de scripts/handlers)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._drop_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS:
            self._drop_stack.append(t)
            return
        if self._drop_stack or t not in _ALLOWED_TAGS:
            return

        safe_attrs: list[str] = []
        if t == "a":
            href_val: str | None = None
            title_val: str | None = None
            for k, v in attrs:
                kl = k.lower()
                if kl == "href" and v and _is_safe_url(v):
                    href_val = v.strip()
                elif kl == "title" and v:
                    title_val = v.strip()
            if href_val:
                safe_attrs.append(f'href="{html.escape(href_val, quote=True)}"')
                safe_attrs.append('target="_blank"')
                safe_attrs.append('rel="noopener noreferrer nofollow"')
            if title_val:
                safe_attrs.append(f'title="{html.escape(title_val, quote=True)}"')
        elif t in ("th", "td"):
            for k, v in attrs:
                kl = k.lower()
                if kl in ("colspan", "rowspan") and v and v.isdigit():
                    safe_attrs.append(f'{kl}="{v}"')

        attr_str = (" " + " ".join(safe_attrs)) if safe_attrs else ""
        if t in _VOID_TAGS:
            self._chunks.append(f"<{t}{attr_str}>")
        else:
            self._chunks.append(f"<{t}{attr_str}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _DROP_CONTENT_TAGS or self._drop_stack:
            return
        if t in _VOID_TAGS:
            self._chunks.append(f"<{t}>")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if self._drop_stack:
            if t == self._drop_stack[-1]:
                self._drop_stack.pop()
            return
        if t in _ALLOWED_TAGS and t not in _VOID_TAGS:
            self._chunks.append(f"</{t}>")

    def handle_data(self, data: str) -> None:
        if self._drop_stack:
            return
        self._chunks.append(html.escape(data, quote=False))

    def get_html(self) -> str:
        return "".join(self._chunks)


def sanitize_email_html(raw_html: str) -> str:
    """Remove scripts, styles, iframes, handlers on* e URLs perigosas do corpo HTML."""
    if not raw_html or not raw_html.strip():
        return ""
    parser = _EmailHTMLSanitizer()
    parser.feed(raw_html)
    parser.close()
    return parser.get_html().strip()
