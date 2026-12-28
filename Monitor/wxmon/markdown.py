"""负责：把微信文章正文 HTML 转成干净的 Markdown。
不负责：定位正文节点（见 article.py）、下载图片。
关键导出：html_to_markdown、visible_chars。
设计原因：微信正文满是内联样式、空 <strong>、懒加载图片（真实地址在 data-src），
通用库会把这些噪音原样带出，所以只保留语义标签，其余一律丢弃。
"""
from __future__ import annotations

import re
from html.parser import HTMLParser

_SKIP = {"script", "style", "svg", "noscript", "head", "iframe", "mpvoice", "mpvideo"}
_BLOCK = {"p", "div", "section", "article", "figure", "figcaption", "header", "footer", "center"}
_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\ufeff]")
_WS = re.compile(r"[ \t\r\n\u3000\xa0]+")


class _Done(Exception):
    """正文根节点已闭合，提前结束解析。"""


class _Converter(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[list[str]] = [[]]
        self.root_depth = 0
        self.started = False
        self.skip_depth = 0
        self.pre_depth = 0
        self.li_depth = 0
        self.lists: list[list] = []  # [ordered, counter]
        self.link_href: list[str] = []
        self.table_depth = 0
        self.rows: list[list[str]] = []
        self.cur_row: list[str] | None = None
        self.images = 0

    # --- buffer helpers -------------------------------------------------
    def _emit(self, s: str) -> None:
        self.stack[-1].append(s)

    def _tail(self) -> str:
        for piece in reversed(self.stack[-1]):
            if piece:
                return piece[-1]
        return "\n"

    def _break(self) -> None:
        self._emit(" " if self.li_depth or self.table_depth else "\n\n")

    def _push(self) -> None:
        self.stack.append([])

    def _pop(self) -> str:
        return "".join(self.stack.pop())

    # --- tag handlers ---------------------------------------------------
    def handle_starttag(self, tag: str, attrs: list) -> None:
        a = dict(attrs)
        if not self.started:
            if tag == "div" and a.get("id") == "js_content":
                self.started = True
                self.root_depth = 1
            return
        if tag == "div":
            self.root_depth += 1
        if tag in _SKIP:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if tag in _BLOCK:
            self._break()
        elif tag == "br":
            self._emit("\n" if not self.table_depth else " ")
        elif re.fullmatch(r"h[1-6]", tag):
            self._break()
            self._push()
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "a":
            self.link_href.append(a.get("href") or "")
            self._push()
        elif tag == "img":
            self._image(a)
        elif tag in ("ul", "ol"):
            self._break()
            self.lists.append([tag == "ol", 0])
        elif tag == "li":
            self._start_li()
        elif tag == "blockquote":
            self._break()
            self._push()
        elif tag == "pre":
            self.pre_depth += 1
            self._break()
            self._push()
        elif tag == "code" and not self.pre_depth:
            self._emit("`")
        elif tag == "hr":
            self._emit("\n\n---\n\n")
        elif tag == "table":
            self.table_depth += 1
            if self.table_depth == 1:
                self.rows = []
        elif tag == "tr" and self.table_depth == 1:
            self.cur_row = []
        elif tag in ("td", "th") and self.table_depth == 1:
            self._push()

    def handle_endtag(self, tag: str) -> None:
        if not self.started:
            return
        if tag in _SKIP:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        if tag in _BLOCK:
            self._break()
        elif re.fullmatch(r"h[1-6]", tag):
            text = self._pop().strip()
            level = min(max(int(tag[1]), 2), 6)
            self._emit(f"\n\n{'#' * level} {text}\n\n" if text else "")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "a":
            self._end_link()
        elif tag in ("ul", "ol"):
            if self.lists:
                self.lists.pop()
            self._break()
        elif tag == "li":
            self.li_depth = max(0, self.li_depth - 1)
        elif tag == "blockquote":
            text = self._pop().strip()
            quoted = "\n".join("> " + ln if ln.strip() else ">" for ln in text.split("\n"))
            self._emit(f"\n\n{quoted}\n\n" if text else "")
        elif tag == "pre":
            code = self._pop().strip("\n")
            self.pre_depth = max(0, self.pre_depth - 1)
            self._emit(f"\n\n```\n{code}\n```\n\n" if code.strip() else "")
        elif tag == "code" and not self.pre_depth:
            self._emit("`")
        elif tag in ("td", "th") and self.table_depth == 1 and self.cur_row is not None:
            cell = self._pop()
            self.cur_row.append(_fix_bold(_WS.sub(" ", cell)).replace("|", "\\|").strip())
        elif tag == "tr" and self.table_depth == 1 and self.cur_row is not None:
            self.rows.append(self.cur_row)
            self.cur_row = None
        elif tag == "table":
            if self.table_depth == 1:
                self._emit(_render_table(self.rows))
            self.table_depth = max(0, self.table_depth - 1)
        if tag == "div":
            self.root_depth -= 1
            if self.root_depth == 0:
                raise _Done

    def handle_data(self, data: str) -> None:
        if not self.started or self.skip_depth:
            return
        if self.pre_depth:
            self._emit(data)
            return
        text = _WS.sub(" ", _ZERO_WIDTH.sub("", data))
        if self._tail() in ("\n", " ") or not self.stack[-1]:
            text = text.lstrip(" ")
        self._emit(text)

    # --- composite elements ---------------------------------------------
    def _image(self, a: dict) -> None:
        src = a.get("data-src") or a.get("src") or ""
        if not src.startswith("http"):
            return
        self.images += 1
        alt = _WS.sub(" ", a.get("alt") or "").strip()
        self._emit(f"\n\n![{alt}]({src})\n\n")

    def _start_li(self) -> None:
        depth = max(len(self.lists), 1)
        marker = "-"
        if self.lists and self.lists[-1][0]:
            self.lists[-1][1] += 1
            marker = f"{self.lists[-1][1]}."
        self._emit("\n" + "  " * (depth - 1) + marker + " ")
        self.li_depth += 1

    def _end_link(self) -> None:
        text = self._pop().strip()
        href = self.link_href.pop() if self.link_href else ""
        if text and href.startswith("http"):
            self._emit(f"[{text}]({href})")
        else:
            self._emit(text)


def _render_table(rows: list[list[str]]) -> str:
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    pad = [r + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(pad[0]) + " |", "|" + " --- |" * width]
    lines += ["| " + " | ".join(r) + " |" for r in pad[1:]]
    return "\n\n" + "\n".join(lines) + "\n\n"


def _fix_bold(line: str) -> str:
    """按从左到右两两配对 `**`，把 `**产品 **` 规整为 `**产品** `，并去掉空加粗。

    必须顺序配对：用跨标记的贪心正则会把 `** | **`（两个相邻加粗之间）误当成一对。
    """
    def fix(m: re.Match) -> str:
        inner = m.group(1)
        core = inner.strip()
        if not core:
            return inner
        lead = inner[: len(inner) - len(inner.lstrip())]
        trail = inner[len(inner.rstrip()):]
        return f"{lead}**{core}**{trail}"

    return re.sub(r"\*\*([^\n]*?)\*\*", fix, line)


def _tidy(md: str) -> str:
    out, in_code = [], False
    for line in md.split("\n"):
        if line.startswith("```"):
            in_code = not in_code
        elif not in_code:
            line = _fix_bold(line)
            line = re.sub(r"(?<=\S) {2,}", " ", line)
            line = re.sub(r"^(\s*(?:[-*]|\d+\.)) {2,}", r"\1 ", line)
        out.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def html_to_markdown(html_from_content_div: str) -> tuple[str, int]:
    """入参必须以正文根节点 `<div id="js_content" ...>` 开头。返回 (markdown, 图片数)。"""
    conv = _Converter()
    try:
        conv.feed(html_from_content_div)
        conv.close()
    except _Done:
        pass
    return _tidy("".join(conv.stack[0])), conv.images


def visible_chars(md: str) -> int:
    """正文可见字符数，用于判断是否抓取不完整（忽略图片、链接地址与空白）。"""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", md)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[#>*`|\-\s]", "", text)
    return len(text)
