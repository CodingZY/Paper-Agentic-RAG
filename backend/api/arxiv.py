# -*- coding: utf-8 -*-
"""api/arxiv.py：arxiv 联网检索下载接口（README「arxiv 检索下载模块」+ TEST_PLAN T6.1）。

- POST /api/arxiv/search   检索（不下载）：LLM 把 question 转检索式 → 返回 cutoff 内论文预览
- POST /api/arxiv/download  下载入库（异步任务）：按 aid 直查 或 按 query 检索 → 下载+完整入库+建图
- 轮询状态走 /api/tasks/{task_id}（papers 模块共享 _tasks 注册表）

检索式生成复用 arxiv_dl.build_arxiv_query（cat: + ti:/abs: + AND/OR，非原话直传）。
"""
import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..ingest import arxiv_dl, pipeline
from ..db import mysql
from . import _tasks

router = APIRouter(prefix="/api/arxiv", tags=["arxiv"])


class SearchReq(BaseModel):
    question: Optional[str] = None     # 自然语言 → LLM 转检索式
    query: Optional[str] = None        # 直接给检索式（优先于 question 的 LLM 转写）
    max_results: int = 10
    cutoff_years: int = 3


class DownloadReq(BaseModel):
    aid: Optional[str] = None          # 直查 arxiv id（最稳）
    query: Optional[str] = None        # 检索式
    question: Optional[str] = None     # 自然语言 → LLM 转检索式
    max_results: int = 10
    cutoff_years: int = 3


@router.post("/search")
def search(req: SearchReq) -> Dict[str, Any]:
    """检索预览（不下载）。query 优先；否则用 question 调 build_arxiv_query 生成检索式。"""
    q = (req.query or "").strip()
    if not q:
        if not req.question or not req.question.strip():
            raise HTTPException(status_code=400, detail="需提供 query 或 question")
        q = arxiv_dl.build_arxiv_query(req.question)
    try:
        results = arxiv_dl.search_list(q, max_results=req.max_results,
                                        cutoff_years=req.cutoff_years)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"arxiv 检索失败: {e}")
    return {"query": q, "results": results, "count": len(results)}


def _run_download(task_id: str, query: str, max_results: int, cutoff_years: int,
                 aid: Optional[str]):
    """后台线程：检索/直查 → 下载 → 逐篇完整入库 → 跨论文建图。"""
    from ..agent.tracing import get_tracer
    try:
        if aid:
            results = [arxiv_dl.search_by_id(aid)]
            results = [r for r in results if r is not None]
        else:
            results = arxiv_dl.search_and_download(query, max_results=max_results,
                                                    cutoff_years=cutoff_years)
        _tasks.update_task(task_id, stage="ingesting",
                           msg=f"检索到 {len(results)} 篇，开始入库")
        pids, rows = [], []
        for r in results:
            meta = arxiv_dl.to_metadata(r)
            _tasks.update_task(task_id, stage="ingesting",
                               msg=f"入库: {meta.get('filename')}")

            def on_stage(stage: str, msg: str = "", _fn=meta.get("filename", "")):
                _tasks.update_task(task_id, stage=stage, msg=f"{_fn}: {msg}")
            tracer = get_tracer("ingest_arxiv", metadata={"aid": meta.get("aid", ""),
                                                          "filename": meta.get("filename", "")})
            try:
                info = pipeline.ingest_arxiv_paper(r, on_stage=on_stage, tracer=tracer)
                rows.append(info)
                if info and info.get("paper_id"):
                    pids.append(info["paper_id"])
            except Exception as e:
                rows.append({"error": str(e)})
            finally:
                tracer.flush()
        if pids:
            try:
                all_node_pids = [n["paper_id"] for n in mysql.list_graph_nodes()]
                pipeline.build_graph(list(set(all_node_pids + pids)))
            except Exception:
                pass
        _tasks.update_task(task_id, status="done", stage="done",
                           msg=f"完成 {len(pids)} 篇入库", paper_ids=pids, results=rows)
    except Exception as e:
        _tasks.update_task(task_id, status="failed", stage="failed",
                           error=str(e), msg=f"失败: {e}")


@router.post("/download")
def download(req: DownloadReq) -> Dict[str, Any]:
    """下载入库（异步）。aid 直查优先；否则 query；否则 question→LLM 检索式。返回 task_id。"""
    if not (req.aid or req.query or req.question):
        raise HTTPException(status_code=400, detail="需提供 aid / query / question")
    q = (req.query or "").strip()
    if not q and req.question and not req.aid:
        q = arxiv_dl.build_arxiv_query(req.question)
    task_id = _tasks.create_task("arxiv_download", label=req.aid or q or req.question)
    _tasks.start_thread(_run_download,
                        args=(task_id, q, req.max_results, req.cutoff_years, req.aid))
    return {"task_id": task_id, "aid": req.aid, "query": q}
