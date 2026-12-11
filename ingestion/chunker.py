# -*- coding: utf-8 -*-
"""父子块切分。

为什么用父子块：
- 子块小（128 字左右）→ 向量更聚焦，检索命中率高；
- 父块大（512 字左右，约等于一个小节）→ 上下文完整，LLM 不会断章取义；
- 子块 metadata 里存 parent_id，命中后按 parent_id 回溯父块。

切分规则：
1. 先按 Markdown 的 `## ` 二级标题切成"父块"（一个父块 = 一个小节）；
2. 父块内部再按句子切"子块"，目标长度 child_size，相邻子块重叠 overlap；
3. 没有任何标题的文档，整篇按 parent_size 切父块。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

from base import logger

# 句子结束符：中文句号/问号/感叹号/分号/换行
_SENT_END = re.compile(r"(?<=[。！？；\n])")


def split_sentences(text: str) -> List[str]:
    """按中文标点把文本切成句子。

    注意：这里**不 strip**，保留句尾的换行和标点，
    否则 Markdown 表格/代码块拼接后会被压成一行。
    """
    parts = [p for p in _SENT_END.split(text) if p.strip()]
    return parts or [text]


def split_by_size(text: str, size: int, overlap: int) -> List[str]:
    """按句子边界拼接成不超过 size 字的块，块间保留 overlap 字的重叠。"""
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]

    sentences = split_sentences(text)
    chunks: List[str] = []
    buf: List[str] = []
    buf_len = 0

    for sent in sentences:
        # 一句话本身就超长：硬切
        if len(sent) > size:
            if buf:
                chunks.append("".join(buf))
                buf, buf_len = [], 0
            for i in range(0, len(sent), size - overlap):
                chunks.append(sent[i:i + size])
            continue

        if buf_len + len(sent) > size and buf:
            chunks.append("".join(buf))
            # 构造重叠：从上一块尾部取 overlap 字
            tail = "".join(buf)[-overlap:] if overlap > 0 else ""
            buf = [tail, sent] if tail else [sent]
            buf_len = len(tail) + len(sent)
        else:
            buf.append(sent)
            buf_len += len(sent)

    if buf:
        chunks.append("".join(buf))
    return [c.strip() for c in chunks if c.strip()]


def split_parents(text: str, parent_size: int) -> List[Tuple[str, str]]:
    """按 `## ` 二级标题切父块，返回 [(小节标题, 小节正文)]。

    文档开头的一级标题（# xxx）只用于展示，不进父块，避免产生"只有一个标题"的空块。
    """
    lines = text.splitlines()
    # 丢掉第一个一级标题行
    if lines and lines[0].startswith("# ") and not lines[0].startswith("## "):
        lines = lines[1:]

    sections: List[Tuple[str, List[str]]] = []
    current_title = "概述"
    current_body: List[str] = []

    for line in lines:
        if line.startswith("## "):
            if current_body and "".join(current_body).strip():
                sections.append((current_title, current_body))
            current_title = line[3:].strip()
            current_body = [line + "\n"]
        else:
            current_body.append(line + "\n")
    if current_body and "".join(current_body).strip():
        sections.append((current_title, current_body))

    # 没有二级标题 → 整篇按长度切
    if not sections:
        body = text.strip()
        return [(f"片段{i + 1}", c) for i, c in enumerate(split_by_size(body, parent_size, 0))]

    parents: List[Tuple[str, str]] = []
    for title, body_lines in sections:
        body = "".join(body_lines).strip()
        if len(body) <= parent_size * 2:
            parents.append((title, body))
        else:
            for i, piece in enumerate(split_by_size(body, parent_size, 0)):
                parents.append((f"{title}（{i + 1}）", piece))
    return parents


def _read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _read_docx(path: Path) -> str:
    import docx

    d = docx.Document(str(path))
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for table in d.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def _read_pptx(path: Path) -> str:
    from pptx import Presentation

    prs = Presentation(str(path))
    parts = []
    for slide in prs.slides:
        for shape in slide.shapes:
            if hasattr(shape, "text") and shape.text.strip():
                parts.append(shape.text.strip())
    return "\n".join(parts)


def load_documents(raw_dir: Path) -> List[Dict[str, str]]:
    """读取 raw 目录下 md / txt / pdf / docx / pptx 文档（LangChain 兼容格式）。"""
    docs: List[Dict[str, str]] = []
    readers = {
        ".pdf": _read_pdf,
        ".docx": _read_docx,
        ".pptx": _read_pptx,
    }
    paths = sorted(
        p for p in raw_dir.rglob("*")
        if p.suffix.lower() in (".md", ".txt", ".pdf", ".docx", ".pptx")
        and not p.name.startswith(".")
    )
    for path in paths:
        try:
            if path.suffix.lower() in (".md", ".txt"):
                text = path.read_text(encoding="utf-8", errors="ignore")
            else:
                text = readers[path.suffix.lower()](path)
        except Exception as e:                        # noqa: BLE001
            logger.warning(f"解析失败，跳过 {path.name}: {e}")
            continue
        if not text.strip():
            continue
        title = path.stem
        for line in text.splitlines():
            if line.startswith("# "):
                title = line[2:].strip()
                break
        docs.append({"doc_id": path.stem, "title": title, "text": text,
                     "source": path.name})
    return docs


def build_chunks(
    raw_dir: Path,
    parent_size: int = 512,
    child_size: int = 128,
    overlap: int = 50,
) -> List[Dict[str, object]]:
    """生成带 parent_id 的子块列表，id 从 1 开始连续编号。"""
    chunks: List[Dict[str, object]] = []
    idx = 0
    for doc in load_documents(raw_dir):
        parents = split_parents(doc["text"], parent_size)
        for p_idx, (section, parent_text) in enumerate(parents):
            parent_id = f"{doc['doc_id']}::{p_idx}"
            for child in split_by_size(parent_text, child_size, overlap):
                idx += 1
                chunks.append({
                    "id": idx,
                    "doc_id": doc["doc_id"],
                    "doc_title": doc["title"],
                    "section": section,
                    "parent_id": parent_id,
                    "parent_text": parent_text[:6000],
                    "text": child,
                    "source": doc["source"],
                })
    return chunks


if __name__ == "__main__":
    # 直接运行本文件时，打印切块统计，便于检查切块质量
    from base import Config

    conf = Config()
    result = build_chunks(conf.RAW_DIR, conf.PARENT_SIZE, conf.CHILD_SIZE, conf.CHUNK_OVERLAP)
    print(f"文档数: {len({c['doc_id'] for c in result})}")
    print(f"父块数: {len({c['parent_id'] for c in result})}")
    print(f"子块数: {len(result)}")
    avg = sum(len(str(c['text'])) for c in result) / max(len(result), 1)
    print(f"子块平均长度: {avg:.1f} 字")
    print("示例子块:", result[0]["text"][:80], "...")
