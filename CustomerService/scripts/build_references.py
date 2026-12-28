#!/usr/bin/env python3
"""把 考生资料/ 下的 PDF、Word 转成带出处标记的 Markdown，写入 Skill 的 references/。

资料更新后重新运行本脚本即可，无需手工改文本：
    uv run --with python-docx --with pypdf python3 scripts/build_references.py

约定：
- 源文件放 SOURCE_DIR；转换结果放 skills/aftersales-qa/references/。
- 每个输出文件首行写明《文件名》，PDF 按页写“【第N页】”，Word 按段落顺序输出。
- 04_客服测试案例 不进入 references（它是验收题，不是规则依据）。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = ROOT / "考生资料"
OUT_DIR = ROOT / "skills" / "aftersales-qa" / "references"

# 源文件 -> (输出文件名, 对客户/客服可读的文件名)
SOURCES = {
    "01_自营商城售后政策_V1.pdf": ("01_自营商城售后政策_V1.md", "自营商城售后政策 V1.0"),
    "02_双十一安心购补充规则.docx": ("02_双十一安心购补充规则.md", "双十一安心购补充规则"),
    "03_客服升级处理指引.pdf": ("03_客服升级处理指引.md", "客服升级处理指引"),
}

PAGE_HEADER = re.compile(r"^星野生活\s*\|.*模拟培训资料\s*\d+\s*$")
SENTENCE_END = "。！？；：”）"


def _is_heading(line: str) -> bool:
    return len(line) <= 14 and not line.endswith(tuple(SENTENCE_END + "，、"))


def _reflow(text: str) -> str:
    """PDF 抽取的文本按版面宽度硬换行；把句内换行接回去，标题单独成行。"""
    out: list[str] = []
    buf = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or PAGE_HEADER.match(line):
            continue
        if _is_heading(line):
            if buf:
                out.append(buf)
                buf = ""
            out.append(f"**{line}**")
            continue
        buf += line
        if line.endswith(tuple(SENTENCE_END)):
            out.append(buf)
            buf = ""
    if buf:
        out.append(buf)
    return "\n".join(out)


def convert_pdf(path: Path, title: str) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    parts = [f"# 《{title}》（源文件：{path.name}，共 {len(reader.pages)} 页）", ""]
    for i, page in enumerate(reader.pages, 1):
        parts += [f"## 【第{i}页】", _reflow(page.extract_text() or ""), ""]
    return "\n".join(parts)


def convert_docx(path: Path, title: str) -> str:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = docx.Document(str(path))
    parts = [f"# 《{title}》（源文件：{path.name}）", ""]
    for el in doc.element.body.iterchildren():
        if el.tag.endswith("}p"):
            text = Paragraph(el, doc).text.strip()
            if text:
                parts.append(text if len(text) > 14 else f"**{text}**")
        elif el.tag.endswith("}tbl"):
            for row in Table(el, doc).rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
    parts.append("")
    return "\n".join(parts)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    missing = [n for n in SOURCES if not (SOURCE_DIR / n).exists()]
    if missing:
        print(f"缺少源文件：{missing}", file=sys.stderr)
        return 2
    for name, (out_name, title) in SOURCES.items():
        src = SOURCE_DIR / name
        body = convert_pdf(src, title) if src.suffix == ".pdf" else convert_docx(src, title)
        (OUT_DIR / out_name).write_text(body, encoding="utf-8")
        print(f"{name} -> references/{out_name} ({len(body)} 字符)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
