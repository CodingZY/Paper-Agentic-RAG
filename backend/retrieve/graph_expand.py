# -*- coding: utf-8 -*-
"""retrieve/graph_expand.py：1 跳图扩展（推理类问题专用）。

对应 TEST_PLAN T4.5 / README「图谱增强检索（推理类问题）」：
- 仅 query_type=reasoning 启用（查找/细节类关闭，避免噪声邻居）；
- 从种子论文沿 graph_edges 取 weight≥0.8 的 1 跳邻居，按 weight 倒序每篇取 top-5；
- 仅 1 跳（2 跳引入噪声，不采用）；邻居论文取其 abstract / deepseek_report 作为扩展上下文。

本模块仅做「种子 → 邻居」的图扩展与去重合并；取邻居论文正文由调用方按需读
（retrieve.hybrid 在 reasoning 场景把邻居 paper_id 的 abstract/deepseek_report 拼入 context）。
"""
from typing import Any, Dict, Iterable, List

from ..ingest import graph


def expand(seed_paper_ids: Iterable[int], top: int = 5,
           weight_threshold: float = graph.OPERATIONAL_WEIGHT_THRESHOLD) -> List[Dict[str, Any]]:
    """对一组种子论文做 1 跳图扩展，合并去重（不含种子自身）。

    :param seed_paper_ids: 种子论文 paper_id 列表（通常为 rerank 后的 top-N 论文）。
    :param top: 每篇种子取 weight 最高的 top 个邻居（默认 5）。
    :param weight_threshold: 仅走 weight≥该值的边。默认 OPERATIONAL_WEIGHT_THRESHOLD(0.1)，
        与真实语料建边阈值一致（graph.WEIGHT_THRESHOLD=0.8 仅 stage3 合成单测用）。
    :return: [{"paper_id","weight","shared"}] 去重后按 weight 降序；种子自身不在结果中。
    """
    seeds = [int(p) for p in seed_paper_ids if p is not None]
    if not seeds:
        return []
    seed_set = set(seeds)

    merged: Dict[int, Dict[str, Any]] = {}     # paper_id -> {weight, shared}
    for pid in seeds:
        for nbr in graph.get_neighbors(pid, top=top, weight_threshold=weight_threshold):
            npid = nbr["paper_id"]
            if npid in seed_set:               # 不把种子当邻居
                continue
            cur = merged.get(npid)
            if cur is None or nbr["weight"] > cur["weight"]:
                merged[npid] = nbr
    return sorted(merged.values(), key=lambda x: x["weight"], reverse=True)


def expand_enabled(query_type: str) -> bool:
    """仅推理类问题启用图扩展（与 README 一致：lookup/deepdive/detail 不扩展）。"""
    return (query_type or "").lower() == "reasoning"
