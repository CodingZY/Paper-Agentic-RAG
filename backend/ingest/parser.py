# -*- coding: utf-8 -*-
"""ingest/parser.py：文件 → 结构化 DataFrame（content / path / page_nums / type）。

流程（对应 README「Knowhere 优化逻辑」+ TEST_PLAN 阶段1）：
- PDF：MinerU 异步 /tasks 解析（return_md + return_content_list），md 落盘 paper_md/，
  由 content_list 构建 DataFrame（含 page_idx、text_level 标题、type）。
- MD/TXT：直接读取，跳过 MinerU，按 `#` 标题合成 blocks 再走同一套 section 逻辑。

DataFrame 列：
- content：分块核心内容富文本（text→正文；image→`![caption](img_path)`；table→table_body HTML）
- path：面包屑，形如 `# 一级 / ## 二级`（复用 chunk_lib.HeadingHierarchy）
- page_nums：所在页码（1-based，跨页用 `起-止`）
- type：text / image / table
"""
import base64
import json
import re
import time
from collections import Counter
from pathlib import Path
from typing import List, Dict, Any, Tuple

import pandas as pd
import requests

from ..config import settings
from .chunk_lib import HeadingHierarchy


# MinerU 的 block.type -> {text,image,table}
# chart：MinerU 把复杂图（如注意力可视化）标为 type=chart，带 img_path、text 为空——
# 与 image 块同构，须视作 image 渲染为 ![](img_path)，否则其图片引用会丢失（connect_to 漏图）。
_TYPE_MAP = {
    "image": "image",
    "table": "table",
    "chart": "image",
}
_TEXT_LIKE = {"text", "list", "aside_text", "page_footnote", "equation"}


# ============================================================
# MinerU 异步解析
# ============================================================
def mineru_parse(pdf_path: Path, return_content_list: bool = True,
                 save_md: bool = True, save_images: bool = True,
                 poll_interval: int = 10, poll_timeout: int = 600
                 ) -> Tuple[str, List[Dict[str, Any]], Dict[str, str]]:
    """调 MinerU 异步 /tasks 解析单个 PDF。

    返回 (md_content, content_list, images)。
    - md 落盘 paper_md/<stem>.md（save_md=True）；
    - 图片落盘 paper_md/<stem>/images/<裸文件名>（save_images=True）：images 是
      `{裸文件名: data:image/...;base64,...}`，img_path('images/<裸>') 去前缀即为 key。
    """
    base = settings.mineru_api
    with open(pdf_path, "rb") as f:
        files = {"files": (pdf_path.name, f, "application/pdf")}
        data = {"backend": "pipeline", "return_md": True,
                "return_content_list": return_content_list,
                "return_images": save_images}
        r = requests.post(f"{base}/tasks", files=files, data=data, timeout=60)
    if r.status_code not in (200, 202):
        raise RuntimeError(f"MinerU submit failed: {r.status_code} {r.text[:200]}")
    task_id = r.json().get("task_id")
    if not task_id:
        raise RuntimeError(f"MinerU no task_id: {r.text[:200]}")

    # 轮询
    deadline = time.time() + poll_timeout
    status = None
    while time.time() < deadline:
        sj = requests.get(f"{base}/tasks/{task_id}", timeout=30).json()
        status = sj.get("status")
        if status in ("completed", "failed", "error", "ready", "success", "done"):
            break
        time.sleep(poll_interval)
    if status != "completed":
        raise RuntimeError(f"MinerU parse not completed: status={status}")

    res = requests.get(f"{base}/tasks/{task_id}/result", timeout=60).json()
    results = res.get("results", {})
    if not results:
        raise RuntimeError(f"MinerU empty results: {json.dumps(res, ensure_ascii=False)[:200]}")
    key = list(results.keys())[0]
    block = results[key] or {}

    md_content = block.get("md_content", "") or ""
    cl = block.get("content_list", [])
    if isinstance(cl, str):
        try:
            cl = json.loads(cl)
        except json.JSONDecodeError:
            cl = []
    images = block.get("images", {}) or {}

    if save_md and md_content:
        settings.paper_md_dir.mkdir(parents=True, exist_ok=True)
        (settings.paper_md_dir / f"{pdf_path.stem}.md").write_text(md_content, encoding="utf-8")
    if save_images and images:
        _save_images(pdf_path.stem, images)

    return md_content, cl, images


def _save_images(stem: str, images: Dict[str, str]) -> int:
    """把 MinerU 返回的 images dict（裸文件名→data URI）物化到 paper_md/<stem>/images/。

    content_list 的 img_path 形如 'images/<裸文件名>'，去掉前缀即为此处 key，
    故物化后保持 'images/<裸>' 相对结构，content 内 ![]() 与 connect_to 直接指向真实文件。
    返回写入文件数。
    """
    img_dir = settings.paper_md_dir / stem / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for fname, data_uri in images.items():
        raw = _decode_data_uri(data_uri)
        if raw is None:
            continue
        (img_dir / fname).write_bytes(raw)
        n += 1
    return n


def _decode_data_uri(data_uri: str) -> bytes:
    """data:image/jpeg;base64,/9j/... → 二进制。非 data URI 或解码失败返回 None。"""
    if not isinstance(data_uri, str) or not data_uri.startswith("data:"):
        return None
    try:
        _, b64 = data_uri.split(",", 1)
        return base64.b64decode(b64)
    except Exception:
        return None


# ============================================================
# content_list blocks → sections → DataFrame
# ============================================================
def _render_block(b: Dict[str, Any]) -> Tuple[str, str, int]:
    """单个 block → (content, mapped_type, page_idx or -1)。"""
    raw_type = b.get("type", "text")
    mapped = _TYPE_MAP.get(raw_type, "text")
    if raw_type in _TEXT_LIKE:
        mapped = "text"

    page_idx = b.get("page_idx")
    page_idx = page_idx if isinstance(page_idx, int) else -1

    if mapped == "image":
        cap = " ".join(b.get("image_caption", []) or [])
        return f"![{cap}]({b.get('img_path', '')})", "image", page_idx
    if mapped == "table":
        body = b.get("table_body", "") or ""
        cap = " ".join(b.get("table_caption", []) or [])
        return ((cap + "\n" if cap else "") + body).strip(), "table", page_idx
    # text-like
    return (b.get("text", "") or "").strip(), "text", page_idx


def _page_range(pages: List[int]) -> str:
    pages = sorted({p for p in pages if p >= 0})
    if not pages:
        return "1"
    if pages[0] == pages[-1]:
        return str(pages[0] + 1)
    return f"{pages[0] + 1}-{pages[-1] + 1}"


def _sections_from_blocks(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """按标题（text_level）切 section，每 section 产出 {content, path, page_nums, type}。"""
    hier = HeadingHierarchy()
    sections: List[Dict[str, Any]] = []
    cur_path = ""
    cur_blocks: List[Dict[str, Any]] = []

    def flush():
        if not cur_blocks:
            return
        parts, types, pages = [], [], []
        for b in cur_blocks:
            content, mapped, page_idx = _render_block(b)
            if content:
                parts.append(content)
            types.append(mapped)
            pages.append(page_idx)
        if not parts:
            return
        dom = (Counter(types).most_common(1)[0][0] if types else "text")
        sections.append({
            "content": "\n\n".join(parts),
            "path": cur_path or "根级",
            "page_nums": _page_range(pages),
            "type": dom,
        })

    for b in blocks:
        lvl = b.get("text_level")
        if lvl:  # 标题：开新 section
            flush()
            hier.observe("#" * int(lvl) + " " + (b.get("text", "") or "").strip())
            cur_path = hier.get_breadcrumb_with_hashes() or "根级"
            cur_blocks = [b]
        else:
            if not cur_path:
                cur_path = hier.get_breadcrumb_with_hashes() or "根级"
            cur_blocks.append(b)
    flush()
    return sections


# ============================================================
# MD/TXT 直读 → 合成 blocks
# ============================================================
_HEADING_RE = re.compile(r'^(#{1,6})\s+(.+)$')


def _md_txt_to_blocks(text: str) -> List[Dict[str, Any]]:
    """把 markdown/txt 按行合成 MinerU 风格 blocks（带 text_level，page_idx=0）。"""
    blocks: List[Dict[str, Any]] = []
    buf: List[str] = []

    def flush_buf():
        nonlocal buf
        if buf:
            blocks.append({"type": "text", "text": "\n".join(buf).strip(), "page_idx": 0})
            buf = []

    for line in text.splitlines():
        m = _HEADING_RE.match(line)
        if m:
            flush_buf()
            blocks.append({"type": "text", "text": m.group(2).strip(),
                            "text_level": len(m.group(1)), "page_idx": 0})
        else:
            if line.strip() == "":
                flush_buf()
            else:
                buf.append(line.rstrip())
    flush_buf()
    return blocks


# ============================================================
# 本地上传提取 abstract/title（T1.6，abstract 来源）
# ============================================================
# inline 标记：Abstract— ... / 摘要：... / Abstract: ...
_ABSTRACT_INLINE_RE = re.compile(
    r'(?:^|\n)\s*(?:\*{0,2})\s*(abstract|摘\s*要)\s*[:：．\.]?\s*[-—–]*\s*',
    re.IGNORECASE,
)
# 正文里常见的下一章节起始（用于截断 abstract）
_NEXT_SECTION_RE = re.compile(
    r'(?:^|\n)\s*(?:#{1,6}\s+\S|'
    r'(?:I|II|III|IV|V|VI|VII|VIII|IX|X)\.\s+[A-Z]|'
    r'Keywords?\s*[:：]|Index\s+Terms)',
    re.IGNORECASE,
)
_HEADING_LINE_RE = re.compile(r'^#{1,6}\s+')


def extract_title_abstract(df) -> Dict[str, str]:
    """从解析后的 DataFrame 提取 title/abstract（本地上传来源，arxiv 来源走 API 不用此）。

    - title：取 path 中第一个一级标题（`# X`）；若无则用第一行 text 内容截断。
    - abstract：优先找独立 Abstract section（path 含 Abstract/摘要）；否则扫描各 section
      内容里的 inline 标记 `Abstract—...`/`摘要：...`，截到下一章节标题/Keywords/Index Terms。
      找不到置空。
    """
    title = ""
    abstract = ""

    # 1) 独立 Abstract section
    for _, row in df.iterrows():
        path = str(row.get("path", "") or "")
        content = str(row.get("content", "") or "").strip()
        if not title:
            m = re.match(r'^#\s+(.+)$', path)
            if m:
                title = m.group(1).strip()
        if not abstract and _is_abstract_section(path, content):
            abstract = _truncate_at_next_heading(content)

    # 2) inline 标记（ProCal 这类：abstract 在首 section 内容里，无独立标题）
    if not abstract:
        for _, row in df.iterrows():
            content = str(row.get("content", "") or "")
            m = _ABSTRACT_INLINE_RE.search(content)
            if m:
                tail = content[m.end():]
                # 截到下一章节/Keywords
                stop = _NEXT_SECTION_RE.search(tail)
                abstract = (tail[:stop.start()] if stop else tail).strip()
                if len(abstract) > 20:
                    break
                abstract = ""

    # 3) title 兜底：第一行非空内容
    if not title:
        for _, row in df.iterrows():
            content = str(row.get("content", "") or "").strip()
            if content:
                title = content.splitlines()[0][:200]
                break
    return {"title": title, "abstract": abstract}


def _is_abstract_section(path: str, content: str) -> bool:
    """独立 Abstract section：path 含 Abstract/摘要，或 content 首行就是 Abstract 标题。"""
    low_path = path.lower()
    if "abstract" in low_path or "摘要" in path:
        return True
    first = content.splitlines()[0] if content else ""
    return bool(re.match(r'^\s*(?:#{0,6}\s*)?(?:abstract|摘\s*要)\b[:：．\.]?\s*$',
                         first, re.IGNORECASE))


def _truncate_at_next_heading(text: str) -> str:
    """独立 Abstract section 的内容截到下一标题之前；首行若是标题则跳过。"""
    lines = text.splitlines()
    out = []
    started = False
    for ln in lines:
        if started and _HEADING_LINE_RE.match(ln):
            break
        if not started and re.match(r'^\s*(?:#{0,6}\s*)?(?:abstract|摘\s*要)\b[:：．\.]?\s*$',
                                    ln, re.IGNORECASE):
            started = True
            continue
        started = True
        out.append(ln)
    return "\n".join(out).strip()


def parse_pdf_df_from_md(md_path) -> pd.DataFrame:
    """从已落盘 md 重建 DataFrame（用于去重命中后仍需摘要等的场景）。"""
    return parse_md_txt(md_path)


# ============================================================
# 对外 API
# ============================================================
def parse_pdf(pdf_path, save_md: bool = True, save_images: bool = True) -> pd.DataFrame:
    """PDF → MinerU → DataFrame(content,path,page_nums,type)。
    md 落盘 paper_md/<stem>.md；图片落盘 paper_md/<stem>/images/（见「图片存储布局」）。
    """
    pdf_path = Path(pdf_path)
    _, content_list, _ = mineru_parse(
        pdf_path, return_content_list=True, save_md=save_md, save_images=save_images
    )
    rows = _sections_from_blocks(content_list)
    return pd.DataFrame(rows, columns=["content", "path", "page_nums", "type"])


def parse_md_txt(path) -> pd.DataFrame:
    """MD/TXT 直读（不调 MinerU）→ DataFrame(content,path,page_nums,type)。"""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    blocks = _md_txt_to_blocks(text)
    rows = _sections_from_blocks(blocks)
    return pd.DataFrame(rows, columns=["content", "path", "page_nums", "type"])


def parse_file(path, save_md: bool = True) -> pd.DataFrame:
    """按扩展名分发：PDF→MinerU；md/txt→直读。"""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".pdf":
        return parse_pdf(p, save_md=save_md)
    if ext in (".md", ".markdown", ".txt"):
        return parse_md_txt(p)
    raise ValueError(f"不支持的文件类型: {ext} ({p.name})")
