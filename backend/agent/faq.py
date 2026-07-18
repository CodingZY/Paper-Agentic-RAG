# -*- coding: utf-8 -*-
"""agent/faq.py：FAQ 历史答案复用（README「相似问题复用走混合检索」+ TEST_PLAN T5.1/T5.2）。

新提问 → embed → Qdrant faqs 向量检索 top-N + MySQL FULLTEXT 词面召回 → RRF 融合取 top-1；
取 top-1 的向量 cosine 分（0-1 标度，RRF 分不在此标度），≥ FAQ_REUSE_THRESHOLD(0.85) 则复用历史答案，
否则走 agent 流程并回写新 FAQ。
"""
import logging
from typing import Any, Dict, Optional

from ..db import mysql, qdrant
from ..ingest import embed, chunker
from ..retrieve import rrf

logger = logging.getLogger("paper_agent.faq")

FAQ_REUSE_THRESHOLD = 0.85      # README「score≥0.85 阈值则复用历史答案」


def store_faq(question: str, answer: str) -> Optional[int]:
    """落一条 FAQ：先入 MySQL 取 faq_id → embed question → upsert faqs 向量 → 回填 qdrant_point_id。"""
    tokens = chunker.tokenize(question)
    rec = mysql.insert_faq(question, answer, question_tokens=tokens)
    faq_id = rec["id"]
    try:
        vec = embed.embed_one(question)
        qdrant.upsert_faq_point(faq_id, vec, payload={"faq_id": faq_id, "question": question})
        mysql.update_faq_answer(faq_id, answer, qdrant_point_id=str(faq_id))
    except Exception as e:
        logger.warning("store_faq: 向量化失败 faq_id=%s: %s", faq_id, e)
    return faq_id


def faq_reuse(question: str, threshold: float = FAQ_REUSE_THRESHOLD,
              top_k: int = 5) -> Optional[Dict[str, Any]]:
    """查历史 FAQ 是否可复用。命中返回 {faq_id, answer, score}，否则 None。

    向量 cosine（top-1）≥ threshold 才复用；RRF 融合 BM25+向量决定 top-1 候选。
    """
    try:
        qvec = embed.embed_one(question)
    except Exception as e:
        logger.warning("faq_reuse: embed 失败: %s", e)
        return None
    vec_hits = qdrant.search_faq_vectors(qvec, top=top_k)        # [{id,score,payload}]
    if not vec_hits and not mysql.list_faqs():
        return None

    lex_hits = mysql.search_faqs_fulltext(question, limit=top_k)  # [{id,score}]

    # RRF 融合（id 统一为 int），取 top-1
    vec_rank = [{"id": int(h["id"]), "score": h["score"]} for h in vec_hits]
    lex_rank = [{"id": int(h["id"]), "score": h["score"]} for h in lex_hits]
    fused = rrf.rrf_fuse([vec_rank, lex_rank], k=60)             # desc [{"id","score"}]
    if not fused:
        return None
    top_id = int(fused[0]["id"])
    # top-1 的向量 cosine 分（0-1 标度）；若向量检索未命中则取融合首项但分低 → 不复用
    vec_score = next((h["score"] for h in vec_hits if int(h["id"]) == top_id), 0.0)
    if vec_score < threshold:
        logger.info("faq 未复用: top1 faq_id=%s vec_score=%.3f < %s", top_id, vec_score, threshold)
        return None
    faq = mysql.get_faq(top_id)
    if not faq or not faq.get("answer"):
        return None
    logger.info("faq 复用: faq_id=%s vec_score=%.3f", top_id, vec_score)
    return {"faq_id": top_id, "answer": faq["answer"], "score": vec_score}
