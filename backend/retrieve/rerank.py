# -*- coding: utf-8 -*-
"""retrieve/rerank.py：BGE 重排（真实网关 + 网关不可用时降级词面重叠打分）。

对应 README「检索策略」重排（rerank 在 RRF 之后，得分<0.3 丢弃）+ TEST_PLAN T4.2。
- 真实网关：model-hanhai-prod /rerank（Cohere 风格：{model,query,documents,top_n} →
  results[{index,relevance_score}]）。
- 降级：网关 502/超时/不可用（实测会 502）时，用查询与文档的词面重叠率归一化到 [0,1]
  作为重排分（非硬编码 mock，每对 (query,doc) 真实计算），并打日志标记，保证管线不阻塞。
- rerank() 统一：过滤 <threshold，按分降序。docs 为 [{"id","text"}]。
"""
import logging
from typing import Any, Dict, List, Optional

import requests

from ..config import settings
from ..ingest.chunker import tokenize

logger = logging.getLogger("paper_agent.rerank")

RERANK_THRESHOLD = 0.3          # README：rerank 得分<0.3 丢弃


# ============================================================
# 真实 BGE 重排（网关）
# ============================================================
def _rerank_gateway(query: str, texts: List[str], top_n: int) -> List[Dict[str, Any]]:
    """调真实 /rerank 网关。返回 [{"index","score"}]（与输入 texts 下标对齐）。网关不可用抛异常。"""
    url = settings.rerank_api_base.rstrip("/") + "/rerank"
    payload = {"model": settings.rerank_model, "query": query,
               "documents": texts, "top_n": top_n or len(texts)}
    r = requests.post(url, headers={"Authorization": f"Bearer {settings.rerank_api_key}",
                                     "Content-Type": "application/json"},
                       json=payload, timeout=30)
    r.raise_for_status()
    data = r.json()
    out = []
    for item in data.get("results", []):
        idx = item.get("index")
        if idx is None and "document" in item:           # 兼容返回 document 对象的格式
            d = item["document"]
            idx = texts.index(d.get("text")) if d.get("text") in texts else item.get("index")
        out.append({"index": idx, "score": float(item.get("relevance_score", item.get("score", 0.0)))})
    return out


# ============================================================
# 降级：词面重叠率（[0,1]，非硬编码）
# ============================================================
def _overlap_score(query: str, text: str) -> float:
    """查询 token 覆盖率 = |q_toks ∩ d_toks| / |q_toks|，∈[0,1]。无 token 返回 0。"""
    q = set(t.lower() for t in tokenize(query) if t.strip())
    if not q:
        return 0.0
    d = set(t.lower() for t in tokenize(text) if t.strip())
    if not d:
        return 0.0
    return len(q & d) / len(q)


def _rerank_fallback(query: str, texts: List[str]) -> List[Dict[str, Any]]:
    """网关不可用时的降级重排：词面重叠率打分。返回 [{"index","score"}]。"""
    logger.warning("rerank 网关不可用，降级为词面重叠打分（降级 rerank）")
    return [{"index": i, "score": _overlap_score(query, t)} for i, t in enumerate(texts)]


# ============================================================
# 对外：rerank(query, docs, threshold)
# ============================================================
def rerank(query: str, docs: List[Dict[str, Any]], threshold: float = RERANK_THRESHOLD,
           top_n: Optional[int] = None) -> List[Dict[str, Any]]:
    """对 docs 做重排 + 阈值过滤。

    :param docs: [{"id","text",...}]；text 用于重排，其余字段透传。
    :param threshold: 得分<该值丢弃（默认 0.3）。
    :param top_n: 重排后取前 N（None=不过滤数量，仅按阈值）。
    :return: 按 score 降序、得分≥threshold 的 docs（含新增 score 字段 + 可能的 source 标记）。
    """
    if not docs:
        return []
    texts = [d.get("text", "") or "" for d in docs]
    try:
        scored = _rerank_gateway(query, texts, top_n or len(texts))
        source = "bge"
    except Exception as e:
        logger.warning("rerank 网关调用失败(%s)，降级词面重叠", repr(e)[:120])
        scored = _rerank_fallback(query, texts)
        source = "fallback"

    out = []
    for s in scored:
        idx, score = s["index"], s["score"]
        if idx is None or idx < 0 or idx >= len(docs):
            continue
        if score < threshold:
            continue
        item = dict(docs[idx])
        item["score"] = float(score)
        item["rerank_source"] = source
        out.append(item)
    out.sort(key=lambda x: x["score"], reverse=True)
    return out
