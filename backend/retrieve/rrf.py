# -*- coding: utf-8 -*-
"""retrieve/rrf.py：RRF（Reciprocal Rank Fusion）融合 —— 纯函数，无副作用。

对应 TEST_PLAN T4.1。BM25 关键词检索与向量语义检索各自给出一个有序结果列表，
RRF 把多路 rank 按 `score = Σ 1/(k + rank)` 融合，rank 为该路内 1-based 排名。
融合后按 score 降序输出，天然解决「某一路分数尺度不同 / 缺失命中」的问题。

纯函数约定：
- 入参是多条「有序命中列表」，每条元素是含稳定 `id` 字段的 dict（或裸 id 字符串/整数）；
- 不依赖任何外部服务（DB/Qdrant/LLM），故最该写单测 —— 输入 rank 列表、断言手算期望。
"""
from typing import Any, Dict, Iterable, List, Union

# RRF 超参数（README「检索策略」：k=60）
RRF_K = 60


def _hit_id(hit: Any) -> str:
    """从命中元素取稳定 id：dict 取 'id'，否则 str(元素)。"""
    if isinstance(hit, dict):
        return str(hit.get("id"))
    return str(hit)


def rrf_fuse(rank_lists: Iterable[List[Any]], k: int = RRF_K) -> List[Dict[str, Any]]:
    """对多路有序结果做 RRF 融合。

    :param rank_lists: 多条有序命中列表（每条按相关性从高到低）。
    :param k: RRF 超参数（默认 60）。
    :return: [{"id":..., "score":...}] 按 score 降序。未出现在任何路的 id 不会出现。
    """
    scores: Dict[str, float] = {}
    for lst in rank_lists:
        if not lst:
            continue
        for rank, hit in enumerate(lst, start=1):          # 1-based 排名
            hid = _hit_id(hit)
            scores[hid] = scores.get(hid, 0.0) + 1.0 / (k + rank)
    ordered = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    # 稳定排序：score 相同时保持首次出现顺序（sorted 稳定）
    return [{"id": hid, "score": s} for hid, s in ordered]


def fuse_hits(bm25_hits: List[Dict[str, Any]], vec_hits: List[Dict[str, Any]],
              k: int = RRF_K) -> List[Dict[str, Any]]:
    """两路（BM25 / 向量）RRF 融合的便捷封装。

    每路元素需含 `id`（chunk 主键 / paper_id 等稳定标识）与可选 `score`（仅用于该路内排序，
    融合只看 rank 位置）。返回融合后 [{"id","score"}] 降序。
    """
    return rrf_fuse([bm25_hits, vec_hits], k=k)
