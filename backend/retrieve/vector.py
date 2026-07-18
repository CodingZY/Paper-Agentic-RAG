# -*- coding: utf-8 -*-
"""retrieve/vector.py：Qdrant 向量语义检索（paper_chunks / paper_abstracts + year 过滤）。

对应 README「检索策略」稠密检索 + TEST_PLAN T4.4 year 过滤。
- search_chunks(query)        → paper_chunks.content_vector（chunk 级，detail 场景）
- search_abstracts(query,year_min) → paper_abstracts.abstract_vector（论文级，lookup/reasoning 场景，
  可加 year payload 过滤）；返回 payload 全字段，供 deepdive 取 deepseek_report。

约定：score 为 Qdrant Cosine 相似度（∈[-1,1]，通常 [0,1]）；id 取 point id（chunk=uuid str，
abstract=paper_id）。
"""
from typing import Any, Dict, List, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, Range

from ..config import settings
from ..db import qdrant
from ..ingest import embed


def _client() -> QdrantClient:
    return QdrantClient(url=settings.qdrant_url, timeout=30)


def _year_filter(year_min: Optional[int]) -> Optional[Filter]:
    """构造 year>=year_min 的 payload 过滤（integer range）。year_min 为 None 返回 None。"""
    if year_min is None:
        return None
    return Filter(must=[FieldCondition(key="year", range=Range(gte=year_min))])


# ============================================================
# chunk 向量检索
# ============================================================
def search_chunks(query: str, top_n: int = 20) -> List[Dict[str, Any]]:
    """向量检索 paper_chunks。返回 [{"id","score","paper_id","chunk_index","path","type","content"}] 降序。"""
    if not query or not query.strip():
        return []
    vec = embed.embed_one(query)
    qc = _client()
    # qdrant-client>=1.10 移除 client.search()，改用 query_points()；
    # 命名向量须用 using= 指定字段（旧 search 的 query_vector={"content_vector":...} 等价）。
    resp = qc.query_points(collection_name="paper_chunks", query=vec,
                           using="content_vector", limit=top_n, with_payload=True)
    hits = resp.points
    out = []
    for h in hits:
        p = h.payload or {}
        out.append({
            "id": str(h.id), "score": float(h.score),
            "paper_id": p.get("paper_id"), "chunk_index": p.get("chunk_index"),
            "path": p.get("path"), "type": p.get("type"), "content": p.get("content") or "",
        })
    return out


# ============================================================
# 论文级 abstract 向量检索（含 year 过滤 + ChunkMetadata 全字段）
# ============================================================
def search_abstracts(query: str, top_n: int = 20,
                     year_min: Optional[int] = None) -> List[Dict[str, Any]]:
    """向量检索 paper_abstracts。返回论文级命中，含 ChunkMetadata 全字段
   （paper_id/title/year/abstract/keywords/entities/deepseek_report）。year_min 启用时仅返回 year≥该值。"""
    if not query or not query.strip():
        return []
    vec = embed.embed_one(query)
    qc = _client()
    flt = _year_filter(year_min)
    resp = qc.query_points(collection_name="paper_abstracts", query=vec,
                           using="abstract_vector", query_filter=flt,
                           limit=top_n, with_payload=True)
    hits = resp.points
    out = []
    for h in hits:
        p = h.payload or {}
        out.append({
            "id": str(h.id), "score": float(h.score),
            "paper_id": p.get("paper_id"), "title": p.get("title"),
            "year": p.get("year"), "abstract": p.get("abstract"),
            "keywords": p.get("keywords"), "entities": p.get("entities"),
            "deepseek_report": p.get("deepseek_report"),
        })
    return out
