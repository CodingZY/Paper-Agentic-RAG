# -*- coding: utf-8 -*-
"""ingest/chunker.py：DataFrame(section) → 面包屑+父子分块 → 入库 paper_chunks。

复用 chunk_lib.split_parent_child（面包屑 + 父子分片），对 parser 产出的每个 section：
- 按 child_size 再切成子块（content）；
- path = section.path（标题面包屑，形如 `# 一级 / ## 二级`）；
- type / page_nums 继承自 section；
- tokens = jieba 中文分词数组（供 BM25）；
- connect_to = 抽取的块内图片/表引用（`images/xxx`）；
- qdrant_point_id 阶段2 向量化后回填，此阶段留空。

入库约定（TEST_PLAN T1.3）：
- 同一 paper_id 下 chunk_index 连续且从 0 开始；
- 重新入库前清理旧 chunk，保证 chunk_index 重新连续。
"""
import re
from pathlib import Path
from typing import List, Dict, Any

import jieba

from ..db import mysql
from ..config import settings
from .chunk_lib import split_parent_child


_IMG_REF_RE = re.compile(r'images/[^\s)"]+')


def tokenize(text: str) -> List[str]:
    """中文分词：去空白、去纯标点，返回非空 token 数组（供 BM25）。"""
    if not text:
        return []
    toks = [t.strip() for t in jieba.lcut(text) if t.strip()]
    return [t for t in toks if not _is_punct(t)]


_PUNCT = set("，。、；：？！“”‘’（）《》【】「」〈〉.,;:!?\"'`()[]{}<>\n\r\t 　·-—/")


def _is_punct(s: str) -> bool:
    return bool(s) and all(ch in _PUNCT for ch in s)


def extract_connect_to(content: str) -> List[str]:
    """抽取块内局部关联：图片/表占位符（images/xxx）。"""
    return _IMG_REF_RE.findall(content or "")


# ============================================================
# DataFrame → chunk rows
# ============================================================
def chunk_dataframe(df, paper_id: int, parent_size: int = None,
                    child_size: int = None) -> List[Dict[str, Any]]:
    """把 parser 的 section DataFrame 切成 paper_chunks 行（不入库，仅返回结构）。

    返回 list[dict]，每个含 paper_id/chunk_index/path/type/content/page_nums/tokens/connect_to/qdrant_point_id。
    chunk_index 在该 paper 内连续从 0 起。
    """
    parent_size = parent_size or settings.parent_size
    child_size = child_size or settings.child_size

    rows: List[Dict[str, Any]] = []
    idx = 0
    for _, section in df.iterrows():
        content = str(section.get("content", "") or "")
        if not content.strip():
            continue
        sec_path = str(section.get("path", "") or "")
        sec_type = str(section.get("type", "text") or "text")
        page_nums = str(section.get("page_nums", "") or "")

        # split_parent_child 在标题 markdown 上才产生子面包屑；此处 section 内容多为正文，
        # 退化为 split_text 递归切分到 child_size，path 继承 section 面包屑。
        _, children = split_parent_child(content, parent_size=parent_size, child_size=child_size)
        if not children:
            children = []  # split_text 保证非空 content 会产出至少一块；兜底

        for child in children:
            c_content = child.content.strip()
            if not c_content:
                continue
            path = child.context_header or sec_path  # 子块面包屑优先，否则继承 section
            rows.append({
                "paper_id": paper_id,
                "chunk_index": idx,
                "path": path,
                "type": sec_type,
                "content": c_content,
                "page_nums": page_nums,
                "tokens": tokenize(c_content),
                "connect_to": extract_connect_to(c_content),
                "qdrant_point_id": None,
            })
            idx += 1
    return rows


# ============================================================
# 入库
# ============================================================
def chunk_and_store(df, paper_id: int, **kw) -> int:
    """切分并入库 paper_chunks。重新入库前清理旧 chunk，保证 chunk_index 从 0 连续。返回入库行数。

    注：此为「强制重分块」安全网（清旧重建）。正常入库入口走 ingest_document 的幂等去重门，
    命中已有论文时不会走到这里（见 README「入库去重（幂等）」）。
    """
    rows = chunk_dataframe(df, paper_id, **kw)
    mysql.delete_chunks_of(paper_id)      # 清旧，保证 chunk_index 重新连续
    if not rows:
        return 0
    mysql.insert_chunks(rows)
    return len(rows)


# ============================================================
# 入库入口（幂等去重门）
# ============================================================
def find_existing_paper(filename: str, title: str = None) -> Dict[str, Any] | None:
    """幂等查重：按 filename 查；arxiv 来源额外按 title 兜底。命中返回 {id, ...}，否则 None。"""
    existing = mysql.get_paper_by_filename(filename)
    if existing:
        return existing
    if title:
        for p in mysql.list_papers():
            if (p.get("title") or "").strip() == title.strip():
                return p
    return None


def ingest_document(path, filename: str = None, title: str = None,
                    abstract: str = None, source: str = "local",
                    authors: Any = None, date: str = None,
                    pdf_url: str = None, **kw) -> Dict[str, Any]:
    """入库入口（幂等去重 + 解析 + 分块）。

    - source='local'：arxiv_papers 不可用，从解析 md 提取 title/abstract（T1.6）；
      source='arxiv'：title/abstract 等由调用方提供（来自 arxiv API）。
    - 去重门：filename(arxiv 额外 title) 已存在 → 跳过 parse/分块，返回已有 paper_id
      （skipped=True，不调 LLM、不分块、不向量化）。
    - 不存在 → 解析 → 入 arxiv_papers → 分块入库。
    返回 {"paper_id","filename","chunks","skipped","created","rows"}。
    """
    from .parser import parse_file, extract_title_abstract

    p = Path(path)
    filename = filename or p.name

    # ---- 幂等去重门 ----
    existing = find_existing_paper(filename, title)
    if existing:
        return {
            "paper_id": existing["id"], "filename": filename,
            "chunks": 0, "skipped": True, "created": False, "rows": None,
            "reason": f"已存在(filename/title命中)，跳过解析与分块",
        }

    # ---- 解析 ----
    df = parse_file(p)

    # ---- 提取 title/abstract（本地上传）----
    if source == "local":
        meta = extract_title_abstract(df)
        if not title:
            title = meta["title"] or p.stem
        if not abstract:
            abstract = meta["abstract"]

    # ---- 入 arxiv_papers（filename 唯一）----
    pdf_url = pdf_url or f"local://{filename}"
    rec = mysql.insert_paper(
        filename=filename, title=title or p.stem, abstract=abstract,
        authors=authors, date=date, pdf_url=pdf_url,
    )
    paper_id = rec["id"]

    # ---- 分块入库 ----
    n = chunk_and_store(df, paper_id, **kw)
    return {
        "paper_id": paper_id, "filename": filename, "chunks": n,
        "skipped": False, "created": rec["created"], "rows": df,
    }


def ingest_file(path, paper_id: int = None, filename: str = None,
                title: str = None, **kw) -> Dict[str, Any]:
    """[兼容旧接口] 端到端解析+分块。新代码请用 ingest_document（带幂等去重）。

    若给定 paper_id 则直接为该论文分块（强制重分块安全网）；否则按 ingest_document 走去重门。
    """
    if paper_id is not None:
        from .parser import parse_file
        df = parse_file(Path(path))
        n = chunk_and_store(df, paper_id, **kw)
        return {"paper_id": paper_id, "filename": filename or Path(path).name,
                "chunks": n, "rows": df}
    return ingest_document(path, filename=filename, title=title, **kw)
