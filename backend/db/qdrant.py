# -*- coding: utf-8 -*-
"""db/qdrant.py：Qdrant 3 collection 管理与 upsert。

collections:
- paper_abstracts（向量字段 abstract_vector，payload=ChunkMetadata）
- paper_chunks   （向量字段 content_vector， payload=Chunk）
- faqs           （向量字段 question_vector， payload={faq_id, question}）

约定：
- 维度 = settings.embed_dimensions（4096），Cosine。
- payload index：paper_abstracts.year(integer)；paper_chunks.type(keyword)、paper_id(integer)。
- point id 用 MySQL 的 chunk/paper/faq 主键字符串，便于双向回填与去重 upsert。
"""
import uuid
import logging
from typing import List, Dict, Any, Optional

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PayloadSchemaType, PointStruct

from ..config import settings

logger = logging.getLogger("paper_agent.qdrant")


# collection 名 -> (向量字段, payload 过滤字段索引)
COLLECTIONS = {
    "paper_abstracts": ("abstract_vector", {"year": "integer"}),
    "paper_chunks": ("content_vector", {"type": "keyword", "paper_id": "integer"}),
    "faqs": ("question_vector", {}),
    "entity_vectors": ("entity_vector", {"name": "keyword"}),
}


def _client() -> QdrantClient:
    return QdrantClient(url=settings.qdrant_url, timeout=30)


def ensure_collections(dim: int = None):
    """幂等建 3 collection（已存在且维度匹配则跳过；维度不匹配则删了重建）。"""
    dim = dim or settings.embed_dimensions
    qc = _client()
    existing = {c.name for c in qc.get_collections().collections}
    for col, (vfield, idxs) in COLLECTIONS.items():
        need_create = False
        if col not in existing:
            need_create = True
        else:
            info = qc.get_collection(col)
            vecs = info.config.params.vectors
            vp = vecs.get(vfield) if isinstance(vecs, dict) else vecs
            if getattr(vp, "size", None) != dim:
                qc.delete_collection(col)
                need_create = True
        if need_create:
            qc.create_collection(
                col,
                vectors_config={vfield: VectorParams(size=dim, distance=Distance.COSINE)},
            )
            for field, typ in idxs.items():
                qc.create_payload_index(col, field,
                                        PayloadSchemaType.INTEGER if typ == "integer"
                                        else PayloadSchemaType.KEYWORD)


def _uuid() -> str:
    return str(uuid.uuid4())


# ============================================================
# paper_chunks（Chunk payload）
# ============================================================
def upsert_chunk_point(chunk_id: int, vector: List[float], payload: Dict[str, Any]) -> str:
    """upsert 一个 chunk 向量。point_id 用 qdrant_point_id（若有）否则新生成 uuid。
    返回 point_id（用于回填 paper_chunks.qdrant_point_id）。
    """
    qc = _client()
    pid = (payload.get("qdrant_point_id") or _uuid())
    qc.upsert("paper_chunks", points=[PointStruct(id=pid, vector={"content_vector": vector},
                                                  payload=_clean(payload))])
    return pid


def get_chunk_point(point_id: str) -> Optional[Dict[str, Any]]:
    qc = _client()
    try:
        pts = qc.retrieve("paper_chunks", ids=[point_id], with_payload=True, with_vectors=False)
    except Exception:
        return None
    if not pts:
        return None
    return pts[0].payload


def delete_chunk_points(point_ids: List[str]):
    if not point_ids:
        return
    qc = _client()
    qc.delete("paper_chunks", points_selector=point_ids)


def delete_abstract_point(paper_id: int):
    """删论文级 abstract 向量（point_id=paper_id）。删论文时调用。"""
    qc = _client()
    try:
        qc.delete("paper_abstracts", points_selector=[paper_id])
    except Exception:
        pass


# ============================================================
# paper_abstracts（ChunkMetadata payload）
# ============================================================
def upsert_abstract_point(paper_id: int, vector: List[float],
                          payload: Dict[str, Any]) -> int:
    """upsert 论文级 abstract 向量。point_id 用 paper_id（无符号整数；一篇一 point，幂等）。
    返回 point_id(=paper_id)。

    注：不可用 str(paper_id)——Qdrant point id 只接受无符号整数或 UUID，"112" 这类非 UUID 字符串
    会被 400 拒绝（"value 112 is not a valid point ID"）。"""
    qc = _client()
    qc.upsert("paper_abstracts", points=[PointStruct(id=paper_id, vector={"abstract_vector": vector},
                                                     payload=_clean(payload))])
    return paper_id


def get_abstract_point(paper_id: int) -> Optional[Dict[str, Any]]:
    qc = _client()
    try:
        pts = qc.retrieve("paper_abstracts", ids=[paper_id], with_payload=True, with_vectors=False)
    except Exception:
        return None
    if not pts:
        return None
    return pts[0].payload


def get_abstract_vectors(paper_ids: List[int]) -> Dict[int, List[float]]:
    """批量取论文级 abstract 向量（B3 paper_cos 复用）。返回 {paper_id: abstract_vector}，缺失的不含键。"""
    pids = [p for p in paper_ids if p is not None]
    if not pids:
        return {}
    qc = _client()
    try:
        pts = qc.retrieve("paper_abstracts", ids=pids, with_payload=False, with_vectors=True)
    except Exception:
        return {}
    out: Dict[int, List[float]] = {}
    for pt in pts:
        vec = pt.vector.get("abstract_vector") if isinstance(pt.vector, dict) else pt.vector
        if vec:
            out[pt.id] = vec
    return out


# ============================================================
# entity_vectors（B3：实体级语义向量缓存，按实体名幂等去重）
# ============================================================
# point_id 用确定性 UUID5（uuid5(NAMESPACE_DNS, name.lower())）→ 跨论文/跨重建复用，
# 避免对同一实体名重复 embed。
def entity_point_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, (name or "").strip().lower()))


def upsert_entity_point(name: str, vector: List[float], etype: Optional[str] = None) -> str:
    """upsert 一个实体向量。point_id = 确定性 UUID5(name.lower())，按名幂等去重。返回 point_id。"""
    qc = _client()
    pid = entity_point_id(name)
    payload = {"name": (name or "").strip().lower(), "type": etype}
    qc.upsert("entity_vectors", points=[PointStruct(id=pid, vector={"entity_vector": vector},
                                                     payload=_clean(payload))])
    return pid


def get_entity_vectors(names: List[str]) -> Dict[str, List[float]]:
    """批量取实体向量（按名）。返回 {name.lower(): entity_vector}，未缓存的不含键。"""
    names = [(n or "").strip().lower() for n in names if n and n.strip()]
    if not names:
        return {}
    qc = _client()
    ids = [entity_point_id(n) for n in names]
    try:
        pts = qc.retrieve("entity_vectors", ids=ids, with_payload=True, with_vectors=True)
    except Exception:
        return {}
    out: Dict[str, List[float]] = {}
    for pt in pts:
        vec = pt.vector.get("entity_vector") if isinstance(pt.vector, dict) else pt.vector
        if vec and pt.payload:
            out[pt.payload.get("name")] = vec
    return out


def get_or_upsert_entity(name: str, embed_fn, etype: Optional[str] = None) -> Optional[List[float]]:
    """取单个实体向量：retrieve 命中则复用，否则调 embed_fn(name) 求向量并 upsert 缓存。返回向量。

    embed_fn: 单文本 embedding 函数（embed.embed_one）。已缓存 → 不调 embed_fn。
    """
    key = (name or "").strip().lower()
    if not key:
        return None
    cached = get_entity_vectors([key])
    if key in cached:
        return cached[key]
    try:
        vec = embed_fn(name)
    except Exception as e:
        logger.warning("get_or_upsert_entity: embed 失败 %r: %s", name, e)
        return None
    if not vec:
        return None
    upsert_entity_point(name, vec, etype)
    return vec


def delete_entity_point(name: str):
    """删除单个实体向量（按名）。图谱一般不主动删（实体按名全局共享，他篇可能复用）。"""
    qc = _client()
    try:
        qc.delete("entity_vectors", points=[entity_point_id(name)])
    except Exception:
        pass


# ============================================================
# faqs（用户提问历史向量，供 FAQ 复用相似度匹配）
# ============================================================
def upsert_faq_point(faq_id: int, vector: List[float],
                     payload: Optional[Dict[str, Any]] = None) -> int:
    """upsert FAQ 向量。point_id 用 faq_id（无符号整数；一条一 point，幂等）。返回 faq_id。"""
    qc = _client()
    qc.upsert("faqs", points=[PointStruct(id=faq_id, vector={"question_vector": vector},
                                          payload=_clean(payload or {"faq_id": faq_id}))])
    return faq_id


def search_faq_vectors(query_vector: List[float], top: int = 5,
                       score_threshold: Optional[float] = None) -> List[Dict[str, Any]]:
    """向量检索相似 FAQ（cosine）。返回 [{id, score, payload}] 倒序，可选 score≥阈值过滤。"""
    qc = _client()
    try:
        resp = qc.query_points("faqs", query=query_vector,
                               using="question_vector", limit=top, with_payload=True)
    except Exception:
        return []
    out = []
    for p in resp.points:
        if score_threshold is not None and (p.score or 0) < score_threshold:
            continue
        out.append({"id": p.id, "score": float(p.score or 0), "payload": p.payload or {}})
    return out


# ============================================================
# 工具
# ============================================================
def _clean(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Qdrant payload 须为 JSON 原生类型；剔除 None 与内部字段。"""
    out = {}
    for k, v in payload.items():
        if k in ("qdrant_point_id",):
            continue
        if v is None:
            continue
        out[k] = v
    return out
