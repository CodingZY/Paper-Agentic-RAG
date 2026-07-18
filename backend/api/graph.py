# -*- coding: utf-8 -*-
"""api/graph.py：知识图谱可视化数据接口（README「知识图谱页 /graph」）。

对应 README API 契约：
- GET /api/graph                 → {nodes:[...], edges:[...]}（论文级节点 + 跨文档连边，前端力导向图渲染）
- GET /api/graph/neighbors/{id}  → 某论文的 1 跳邻居（weight≥COS_THRESHOLD，推理类图扩展可视化/高亮）

节点取 graph_nodes（与 arxiv_papers 一对一）+ arxiv_papers.title/year；边取 graph_edges。
B3 语义化连边（README「语义化连边 B3」）：weight = α·paper_cos+(1-α)·entity_cos，连边 weight≥
COS_THRESHOLD(0.55)；graph_edges.shared_entities 为 top-3 语义实体对 list[{a,b,cos}]（非旧精确串）。
前端按 weight≥COS_THRESHOLD 过滤展示（建边时已过阈值，此处全量返回交前端编码边粗细/tooltip）。
"""
from typing import Any, Dict, List

from fastapi import APIRouter

from ..db import mysql
from ..ingest import graph

router = APIRouter(prefix="/api/graph", tags=["graph"])


@router.get("")
def get_graph() -> Dict[str, Any]:
    """全量知识图谱数据：nodes（论文级）+ edges（跨文档）。"""
    # 论文 id → title/date，供节点显示
    papers = {p["id"]: p for p in mysql.list_papers()}

    nodes: List[Dict[str, Any]] = []
    for n in mysql.list_graph_nodes():
        pid = n["paper_id"]
        p = papers.get(pid, {})
        date = (p.get("date") or "")
        year = int(date[:4]) if (date[:4] or "").isdigit() else None
        nodes.append({
            "paper_id": pid,
            "title": p.get("title") or f"paper #{pid}",
            "year": year,
            "date": date or None,
            "pdf_url": p.get("pdf_url"),
            "top_keywords": n.get("top_keywords") or [],
            "top_entities": n.get("top_entities") or [],
            "top_summary": n.get("top_summary") or "",
        })

    edges: List[Dict[str, Any]] = []
    for e in mysql.get_all_edges():
        edges.append({
            "id": e["id"],
            "src": e["src_paper_id"],
            "dst": e["dst_paper_id"],
            "shared_entities": e.get("shared_entities") or [],
            "weight": e.get("weight"),
        })
    return {"nodes": nodes, "edges": edges, "count": {"nodes": len(nodes), "edges": len(edges)}}


@router.get("/neighbors/{paper_id}")
def get_neighbors(paper_id: int, top: int = 5) -> Dict[str, Any]:
    """某论文的 1 跳邻居（B3 语义 weight≥COS_THRESHOLD，按 weight 倒序取 top）。"""
    nbrs = graph.get_neighbors(paper_id, top=top)
    papers = {p["id"]: p for p in mysql.list_papers()}
    out = []
    for n in nbrs:
        pid = n["paper_id"]
        p = papers.get(pid, {})
        out.append({
            "paper_id": pid,
            "title": p.get("title") or f"paper #{pid}",
            "weight": n["weight"],
            "shared": n.get("shared") or [],
        })
    return {"paper_id": paper_id, "neighbors": out, "count": len(out)}
