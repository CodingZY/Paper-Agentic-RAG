# -*- coding: utf-8 -*-
"""api/yuque.py：语雀 Lakebook 导入接口。

- POST /api/yuque/scan   扫 yueque/ 下 .lakebook，返回文档清单（只读 meta）
- POST /api/yuque/import  勾选的文档 → 后台逐篇 ingest_yuque（复用 _tasks 状态机）
"""
import time
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import settings
from ..ingest import yuque_lakebook, pipeline
from . import _tasks

router = APIRouter(prefix="/api/yuque", tags=["yuque"])


class ImportReq(BaseModel):
    docs: List[Dict[str, str]]   # [{file, slug}]


@router.post("/scan")
def scan() -> Dict[str, Any]:
    """扫 yueque/ 下所有 .lakebook，返回 [{file, doc_count, docs:[{title,slug}]}]。"""
    books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
    return {"books": books, "count": len(books)}


def _run_import(task_id: str, docs: List[Dict[str, str]]):
    """后台线程：逐篇 read_doc_md + ingest_yuque + arxiv 搜索间隔。"""
    from ..agent.tracing import get_tracer
    results = []
    pids = []
    # 一次性读 meta 拿 title 映射（避免每篇重扫）
    all_books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
    title_map = {}
    for b in all_books:
        for dd in b["docs"]:
            title_map[(b["file"], dd["slug"])] = dd["title"]

    for i, d in enumerate(docs):
        file, slug = d.get("file"), d.get("slug")
        title = title_map.get((file, slug), "")

        def on_stage(stage: str, msg: str = "", _t=title):
            _tasks.update_task(task_id, stage=stage, msg=f"{_t[:30]}: {msg}")
        tracer = get_tracer("ingest_yuque", metadata={"slug": slug, "title": title})
        try:
            md = yuque_lakebook.read_doc_md(settings.yuque_dir / file, slug)
            info = pipeline.ingest_yuque(title, md, slug, on_stage=on_stage, tracer=tracer)
            results.append({"slug": slug, "title": title, **info})
            if info.get("paper_id"):
                pids.append(info["paper_id"])
        except Exception as e:
            results.append({"slug": slug, "title": title, "error": str(e)})
        finally:
            tracer.flush()
        # arxiv 搜索间隔（防 429，非最后一篇）
        if i < len(docs) - 1:
            time.sleep(settings.arxiv_search_interval)
    _tasks.update_task(task_id, status="done", stage="done",
                       msg=f"完成 {len(results)} 篇（入库 {len(pids)}）",
                       paper_ids=pids, results=results)


@router.post("/import")
def import_docs(req: ImportReq) -> Dict[str, Any]:
    if not req.docs:
        raise HTTPException(status_code=400, detail="未选择文档")
    task_id = _tasks.create_task("yuque_import", label=f"{len(req.docs)} 篇语雀笔记")
    _tasks.start_thread(_run_import, args=(task_id, req.docs))
    return {"task_id": task_id, "count": len(req.docs)}
