# -*- coding: utf-8 -*-
"""retrieve/bm25.py：BM25 关键词检索（rank_bm25）。

对应 README「检索策略」BM25 稀疏检索 + TEST_PLAN T4.1 的 BM25 一路。
- chunk 级：对 paper_chunks.tokens 建 BM25 索引，返回 chunk 命中（供 detail 场景）；
- 论文级：对 arxiv_papers(title+abstract) 在线分词建索引，返回论文命中（供 lookup/reasoning 场景）。

token 复用 ingest.chunker.tokenize（jieba 去标点），保证入库与检索同口径。
每次调用现建索引（库规模 ~1k chunk，<1s）；测试可重复。
"""
from typing import Any, Dict, List

from rank_bm25 import BM25Okapi

from ..db import mysql
from ..ingest.chunker import tokenize


# ============================================================
# chunk 级 BM25
# ============================================================
def _load_chunks_corpus():
    """加载全部 paper_chunks → (ids, paper_ids, metas, corpus)。

    corpus 为 tokens 列表；tokens 为 None/空时退化为对 content 现场分词，保证不漏。
    """
    rows: List[Dict[str, Any]] = []
    with mysql._conn() as c:
        with c.cursor(mysql.pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT id, paper_id, chunk_index, path, type, content, tokens "
                        "FROM paper_chunks ORDER BY id")
            rows = list(cur.fetchall())
    ids, paper_ids, metas, corpus = [], [], [], []
    for r in rows:
        toks = mysql._from_json(r.get("tokens"))
        if not toks:
            toks = tokenize(r.get("content") or "")
        if not toks:                          # 无 token 的块不进索引
            continue
        ids.append(str(r["id"]))
        paper_ids.append(r["paper_id"])
        metas.append({"id": str(r["id"]), "paper_id": r["paper_id"],
                      "chunk_index": r["chunk_index"], "path": r.get("path"),
                      "type": r.get("type"), "content": r.get("content") or ""})
        corpus.append(toks)
    return ids, paper_ids, metas, corpus


def search_chunks(query: str, top_n: int = 20) -> List[Dict[str, Any]]:
    """BM25 检索 chunk。返回 [{"id","score","paper_id","chunk_index","path","type","content"}] 降序。"""
    q_toks = tokenize(query)
    if not q_toks:
        return []
    ids, paper_ids, metas, corpus = _load_chunks_corpus()
    if not corpus:
        return []
    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(q_toks)
    ranked = sorted(range(len(corpus)), key=lambda i: scores[i], reverse=True)
    out = []
    for i in ranked[:top_n]:
        if scores[i] <= 0:                    # bm25 0 分视为不命中
            break
        out.append({**metas[i], "score": float(scores[i])})
    return out


# ============================================================
# 论文级 BM25（title + abstract）
# ============================================================
def _load_papers_corpus():
    rows = mysql.list_papers()
    ids, metas, corpus = [], [], []
    for p in rows:
        text = f"{p.get('title','') or ''} {p.get('abstract','') or ''}"
        toks = tokenize(text)
        if not toks:
            continue
        ids.append(str(p["id"]))
        metas.append({"id": str(p["id"]), "paper_id": p["id"], "title": p.get("title"),
                      "abstract": p.get("abstract")})
        corpus.append(toks)
    return ids, metas, corpus


def search_papers(query: str, top_n: int = 20) -> List[Dict[str, Any]]:
    """BM25 检索论文（title+abstract）。返回 [{"id","score","paper_id","title","abstract"}] 降序。"""
    q_toks = tokenize(query)
    if not q_toks:
        return []
    ids, metas, corpus = _load_papers_corpus()
    if not corpus:
        return []
    bm25 = BM25Okapi(corpus)
    scores = bm25.get_scores(q_toks)
    ranked = sorted(range(len(corpus)), key=lambda i: scores[i], reverse=True)
    out = []
    for i in ranked[:top_n]:
        if scores[i] <= 0:
            break
        out.append({**metas[i], "score": float(scores[i])})
    return out
