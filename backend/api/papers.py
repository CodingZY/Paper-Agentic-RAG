# -*- coding: utf-8 -*-
"""api/papers.py：论文库管理接口（README「资料管理页 /upload」+ TEST_PLAN T6.1/T6.2/T6.3/T6.4）。

- GET    /api/papers              论文列表（含 chunks/报告/节点状态）
- GET    /api/papers/{id}         单篇详情（论文 + chunks 数 + 报告 + 图节点）
- DELETE /api/papers/{id}         级联删除（MySQL ON DELETE CASCADE + Qdrant 点清理，T6.3）
- POST   /api/papers/upload       本地上传（可批量）→ 异步入库，返回 task_id（T6.2 状态机）
- GET    /api/tasks/{task_id}     轮询任务状态（T6.2 阶段 + T6.4 超时兜底时间戳）
"""
import shutil
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, UploadFile, File, HTTPException

from ..config import settings
from ..db import mysql, qdrant
from ..ingest import pipeline
from . import _tasks

router = APIRouter(prefix="/api/papers", tags=["papers"])


def _paper_row(p: Dict[str, Any]) -> Dict[str, Any]:
    """arxiv_papers 行（含 chunks/has_report/has_node 统计）→ 前端列表字段。"""
    date = p.get("date") or ""
    year = int(date[:4]) if (date[:4] or "").isdigit() else None
    return {
        "id": p["id"],
        "filename": p.get("filename") or "",
        "title": p.get("title") or "",
        "year": year,
        "date": date or None,
        "pdf_url": p.get("pdf_url"),
        "abstract": (p.get("abstract") or "")[:300],
        "chunks": int(p.get("chunks") or 0),
        "has_report": bool(p.get("has_report")),
        "has_node": bool(p.get("has_node")),
        "source": "local" if (p.get("pdf_url") or "").startswith("local://") else "arxiv",
    }


@router.get("")
def list_papers() -> Dict[str, Any]:
    """全量论文列表（一条 SQL 带 stats，避免 N+1）。按 id 倒序，新入库在前。"""
    rows = [_paper_row(p) for p in mysql.list_papers_stats()]
    return {"papers": rows, "count": len(rows)}


@router.get("/{paper_id}")
def get_paper_detail(paper_id: int) -> Dict[str, Any]:
    """单篇详情：论文 + 报告七字段 + 图节点(kw/ent) + chunks 数。"""
    p = mysql.get_paper(paper_id)
    if p is None:
        raise HTTPException(status_code=404, detail=f"paper {paper_id} 不存在")
    date = p.get("date") or ""
    year = int(date[:4]) if (date[:4] or "").isdigit() else None
    report = mysql.get_report(paper_id) or {}
    node = mysql.get_graph_node(paper_id) or {}
    chunks = mysql.get_chunks(paper_id)
    return {
        "id": paper_id,
        "filename": p.get("filename"),
        "title": p.get("title"),
        "year": year,
        "date": date or None,
        "pdf_url": p.get("pdf_url"),
        "abstract": p.get("abstract"),
        "authors": p.get("authors"),
        "source": "local" if (p.get("pdf_url") or "").startswith("local://") else "arxiv",
        "report": report,
        "top_keywords": node.get("top_keywords") or [],
        "top_entities": node.get("top_entities") or [],
        "chunks": len(chunks),
    }


@router.delete("/{paper_id}")
def delete_paper(paper_id: int) -> Dict[str, Any]:
    """级联删除：MySQL（arxiv_papers/报告/节点/边/chunks 走 ON DELETE CASCADE）+ Qdrant 点清理。"""
    p = mysql.get_paper(paper_id)
    if p is None:
        raise HTTPException(status_code=404, detail=f"paper {paper_id} 不存在")
    # 先取 chunk 的 qdrant point id，删 Qdrant chunk 点
    chunk_ids = [c.get("qdrant_point_id") for c in mysql.get_chunks(paper_id)
                 if c.get("qdrant_point_id")]
    if chunk_ids:
        try:
            qdrant.delete_chunk_points(chunk_ids)
        except Exception:
            pass
    # 删论文级 abstract 向量（point_id=paper_id）
    try:
        qdrant.delete_abstract_point(paper_id)
    except Exception:
        pass
    n = mysql.delete_paper(paper_id)   # MySQL 级联：报告/节点/边/chunks 一并删
    return {"deleted": True, "paper_id": paper_id, "rows_affected": n}


# ============================================================
# 上传 + 异步任务（T6.2 状态机 / T6.4 超时兜底）
# ============================================================
def _run_upload(task_id: str, saved_paths: List[Path]):
    """后台线程：对每个已落盘文件跑 ingest_local_file，逐篇上报阶段。"""
    from ..agent.tracing import get_tracer
    results = []
    pids = []
    for fp in saved_paths:
        def on_stage(stage: str, msg: str = "", _fn=fp.name):
            _tasks.update_task(task_id, stage=stage, msg=f"{_fn}: {msg}")
        tracer = get_tracer("ingest_local", metadata={"filename": fp.name})
        try:
            _tasks.update_task(task_id, stage="parsing", msg=f"{fp.name}: 开始")
            info = pipeline.ingest_local_file(fp, on_stage=on_stage, tracer=tracer)
            results.append({"filename": fp.name, **info})
            if info.get("paper_id"):
                pids.append(info["paper_id"])
        except Exception as e:
            results.append({"filename": fp.name, "error": str(e)})
        finally:
            tracer.flush()
    # 入库新论文后重建图谱：新论文 + 所有已有图节点一起建边，让新论文连上已有图谱
    if pids:
        try:
            all_node_pids = [n["paper_id"] for n in mysql.list_graph_nodes()]
            pipeline.build_graph(list(set(all_node_pids + pids)))
        except Exception:
            pass
    _tasks.update_task(task_id, status="done", stage="done",
                       msg=f"完成 {len(results)} 篇", paper_ids=pids, results=results)


@router.post("/upload")
async def upload(files: List[UploadFile] = File(...)) -> Dict[str, Any]:
    """本地上传（可批量）。PDF/MD/TXT。落 paper_pdf/ 后异步入库，返回 task_id。

    幂等：同名 filename 已完整入库 → ingest_local_file 内部跳过（不重复消耗 token）。
    """
    if not files:
        raise HTTPException(status_code=400, detail="未提供文件")
    settings.paper_pdf_dir.mkdir(parents=True, exist_ok=True)
    saved: List[Path] = []
    skipped_names = []
    for f in files:
        if not f.filename:
            continue
        dst = settings.paper_pdf_dir / f.filename
        # 幂等：已完整入库的同名文件直接跳过上传
        existing = mysql.get_paper_by_filename(f.filename)
        if existing and pipeline._is_complete(existing["id"]):
            skipped_names.append(f.filename)
            continue
        with open(dst, "wb") as out:
            out.write(await f.read())
        saved.append(dst)
    task_id = _tasks.create_task("upload", label=",".join(f.filename for f in files if f.filename))
    if not saved:
        _tasks.update_task(task_id, status="done", stage="done",
                           msg=f"全部 {len(skipped_names)} 篇已完整入库，跳过",
                           results=[{"filename": n, "skipped": True} for n in skipped_names])
        return {"task_id": task_id, "uploaded": 0, "skipped": len(skipped_names)}
    _tasks.start_thread(_run_upload, args=(task_id, saved))
    return {"task_id": task_id, "uploaded": len(saved), "skipped": len(skipped_names)}
