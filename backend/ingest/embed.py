# -*- coding: utf-8 -*-
"""ingest/embed.py：向量化 + 入 Qdrant + 回填。

对应 TEST_PLAN：
- T2.1 embedding 维度核对（dimensions=EMBED_DIMENSIONS）
- T2.2 chunk contextual 向量入 paper_chunks（Chunk payload）并回填 qdrant_point_id；payload.content 存原文
- T2.3 abstract 向量入 paper_abstracts（ChunkMetadata payload）

约定：
- embedding 须显式传 dimensions（qwen3-embedding-8b 原生 4096，支持 Matryoshka 截断）。
- chunk 向量 = embed(f"{path}\n{content}")（contextual embedding），但 payload.content 存原文。
- chunk point_id 写回 paper_chunks.qdrant_point_id（按主键 id）。
- abstract point_id = str(paper_id)（一篇一 point，幂等）。
"""
from typing import List, Dict, Any
from openai import OpenAI

from ..config import settings
from ..db import mysql, qdrant


# ============================================================
# embedding
# ============================================================
def _client() -> OpenAI:
    return OpenAI(base_url=settings.embed_api_base, api_key=settings.embed_api_key, timeout=60)


def embed_texts(texts: List[str]) -> List[List[float]]:
    """批量 embedding，显式传 dimensions=EMBED_DIMENSIONS。返回向量列表。"""
    if not texts:
        return []
    c = _client()
    r = c.embeddings.create(
        model=settings.embed_model, input=texts,
        extra_body={"dimensions": settings.embed_dimensions},
    )
    # 按 index 对齐
    out = [None] * len(texts)
    for d in r.data:
        out[d.index] = d.embedding
    return out


def embed_one(text: str) -> List[float]:
    return embed_texts([text])[0]


# ============================================================
# 实体级向量化（B3：实体语义向量缓存，供图谱 entity_cos）
# ============================================================
def embed_entities(names: List[str]) -> List[List[float]]:
    """批量对实体名求向量（显式透传 dimensions=4096，与 entity_vectors collection 一致）。

    用于 graph.build_edges 预热未缓存的实体向量。返回向量列表，按输入顺序对齐。
    """
    if not names:
        return []
    return embed_texts(names)


# ============================================================
# chunk 向量化（contextual path + content）
# ============================================================
def embed_chunks(paper_id: int, chunks: List[Dict[str, Any]] = None) -> int:
    """对该论文所有 chunk 做 contextual embedding，入 paper_chunks collection 并回填 qdrant_point_id。

    - chunks 为空则从 MySQL 取该论文全部 chunk。
    - 向量文本 = f"{path}\n{content}"；payload.content 存原文。
    返回处理 chunk 数。
    """
    if chunks is None:
        chunks = mysql.get_chunks(paper_id)
    if not chunks:
        return 0

    # 批量求向量（contextual：path + content）
    embed_inputs = [f"{c.get('path','')}\n{c.get('content','')}" for c in chunks]
    vectors = embed_texts(embed_inputs)

    for c, vec in zip(chunks, vectors):
        payload = {
            "paper_id": paper_id,
            "chunk_index": c["chunk_index"],
            "path": c.get("path"),
            "type": c.get("type"),
            "content": c.get("content"),        # 存原文（非拼 path 版）
            "tokens": c.get("tokens"),
            "connect_to": c.get("connect_to"),
            "page_nums": c.get("page_nums"),
        }
        # 已有 point id 则复用（重向量化幂等），否则生成
        pid = c.get("qdrant_point_id") or None
        if pid:
            payload["qdrant_point_id"] = pid
        point_id = qdrant.upsert_chunk_point(c["id"], vec, payload)
        mysql.update_qdrant_point_id(c["id"], point_id)
    return len(chunks)


# ============================================================
# abstract 向量化（ChunkMetadata）
# ============================================================
def embed_abstract(paper_id: int, chunk_metadata: Dict[str, Any]) -> str:
    """abstract 向量入 paper_abstracts，payload=ChunkMetadata。返回 point_id(=str(paper_id))。"""
    vector = embed_one(chunk_metadata.get("abstract", ""))
    payload = {
        "paper_id": paper_id,
        "title": chunk_metadata.get("title"),
        "year": chunk_metadata.get("year"),
        "abstract": chunk_metadata.get("abstract"),
        "keywords": chunk_metadata.get("keywords"),
        "entities": chunk_metadata.get("entities"),
        "deepseek_report": chunk_metadata.get("deepseek_report"),
    }
    return qdrant.upsert_abstract_point(paper_id, vector, payload)


# ============================================================
# 组装 ChunkMetadata（论文级）
# ============================================================
def build_chunk_metadata(paper: Dict[str, Any], report: Dict[str, Any],
                         keywords: List[str], entities: List[Dict[str, Any]],
                         year: int = None) -> Dict[str, Any]:
    """组装论文级 ChunkMetadata（入 paper_abstracts 的 payload）。

    year 从 paper['date'] 解析（YYYY-MM → int）；abstract/top_summary=paper['abstract']；
    deepseek_report=七字段报告序列化。
    """
    date = paper.get("date") or ""
    if year is None:
        m = str(date)[:4]
        year = int(m) if m.isdigit() else None
    return {
        "paper_id": paper["id"],
        "title": paper.get("title"),
        "year": year,
        "abstract": paper.get("abstract"),
        "keywords": keywords,
        "entities": entities,
        "deepseek_report": report,
    }
