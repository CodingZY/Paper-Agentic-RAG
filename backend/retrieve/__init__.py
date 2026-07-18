# -*- coding: utf-8 -*-
"""retrieve：混合检索引擎（TEST_PLAN 阶段 4）。

模块：
- rrf.py        — RRF 融合（纯函数，最该写单测）
- bm25.py       — BM25 关键词检索（rank_bm25，chunk 级 + 论文级）
- vector.py     — Qdrant 向量语义检索（paper_chunks / paper_abstracts + year 过滤）
- rerank.py     — BGE 重排（真实网关 + 网关不可用时降级词面重叠打分）
- router.py     — 四场景路由（LLM 分类 + 规则兜底 → collection/字段 + year 过滤）
- graph_expand.py — 1 跳图扩展（复用 ingest.graph.get_neighbors，推理类专用）
- hybrid.py     — 编排：路由 → bm25+向量 RRF → rerank → [图扩展] → context+trace
"""
