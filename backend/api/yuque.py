# -*- coding: utf-8 -*-
"""api/yuque.py：语雀 Lakebook 导入接口（v2：预检匹配 + 人工确认纠错）。

- POST /api/yuque/scan     列 lakebook 文档（含 imported 标记）
- POST /api/yuque/precheck 对勾选文档 arxiv 搜 + 标题校验，返回匹配对比（不入库）
- POST /api/yuque/recheck  单篇重搜（id 或名字）
- POST /api/yuque/import   确认的文档（带 aid）→ 后台逐篇 ingest_yuque
"""
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import settings
from ..db import mysql, qdrant
from ..ingest import arxiv_dl, yuque_lakebook, pipeline
from . import _tasks

router = APIRouter(prefix="/api/yuque", tags=["yuque"])


def _complete_filenames() -> Dict[str, int]:
    """批量取「已完整入库」的 {filename: paper_id}（MySQL 三项 + Qdrant abstract_point 批量）。

    替代逐篇 _is_complete（N+1，104 篇 9s）。一条 SQL 取 chunks+report+node 齐的 paper_id，
    再批量查 qdrant abstract 向量补判，最后映射成 {filename: paper_id}。
    """
    pids = mysql.list_complete_paper_ids()
    if not pids:
        return {}
    try:
        have_abs = set(k for k, v in qdrant.get_abstract_vectors(pids).items() if v)
    except Exception:
        have_abs = set(pids)  # qdrant 失败时降级：只按 MySQL 三项判
    complete_pids = [pid for pid in pids if pid in have_abs]
    return mysql.get_filenames_by_ids(complete_pids)


# ---- 请求模型 ----
class PrecheckReq(BaseModel):
    docs: List[Dict[str, str]]           # [{file, slug}]


class RecheckReq(BaseModel):
    query: str
    is_id: bool = False


class ImportReq(BaseModel):
    docs: List[Dict[str, Any]]            # [{file, slug, aid?}]


# ---- scan：含 imported 标记 ----
@router.post("/scan")
def scan() -> Dict[str, Any]:
    """列 yueque/ 下 .lakebook，docs 带 imported 标记 + imported_paper_id（批量判定，避免 N+1）。"""
    books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
    fn_to_pid = _complete_filenames()  # {filename: paper_id}
    complete = set(fn_to_pid.keys())
    for b in books:
        for d in b["docs"]:
            d["imported"] = d["slug"] in complete
            if d["imported"]:
                d["imported_paper_id"] = fn_to_pid.get(d["slug"])
    return {"books": books, "count": len(books)}


# ---- precheck：arxiv 搜 + 标题校验（不入库）----
def _arxiv_meta_by_title(title: str) -> Optional[Dict[str, Any]]:
    """search_top1(title) → to_metadata，搜不到 None。"""
    r = arxiv_dl.search_top1(title)
    if r is None:
        return None
    return arxiv_dl.to_metadata(r)


@router.post("/precheck")
def precheck(req: PrecheckReq) -> Dict[str, Any]:
    """对勾选文档 arxiv 搜 + 标题校验，返回 [{slug,yuque_title,arxiv_title,aid,abstract,matched}]。"""
    if not req.docs:
        raise HTTPException(status_code=400, detail="未选择文档")
    # 按文件读 meta 拿 title 映射（避免全盘扫所有 lakebook）
    title_map = {}
    files = {d.get("file") for d in req.docs if d.get("file")}
    for f in files:
        try:
            for dd in yuque_lakebook.read_meta(settings.yuque_dir / f):
                title_map[(f, dd["slug"])] = dd["title"]
        except Exception:
            pass

    items = []
    for i, d in enumerate(req.docs):
        file, slug = d.get("file"), d.get("slug")
        yuque_title = title_map.get((file, slug), "")
        try:
            meta = _arxiv_meta_by_title(yuque_title)
        except Exception:
            meta = None
        if meta is None:
            items.append({"slug": slug, "yuque_title": yuque_title,
                          "arxiv_title": "", "aid": "", "abstract": "", "matched": False})
        else:
            matched = arxiv_dl.title_match(yuque_title, meta.get("title", ""))
            items.append({"slug": slug, "yuque_title": yuque_title,
                          "arxiv_title": meta.get("title", ""), "aid": meta.get("aid", ""),
                          "abstract": (meta.get("abstract", "") or "")[:80], "matched": matched})
        if i < len(req.docs) - 1:
            time.sleep(settings.arxiv_search_interval)
    return {"items": items}


# ---- recheck：单篇重搜（id 或名字）----
@router.post("/recheck")
def recheck(req: RecheckReq) -> Dict[str, Any]:
    """id → search_by_id；名字 → search_top1。返回 {arxiv_title,aid,abstract}，搜到空。"""
    try:
        if req.is_id:
            r = arxiv_dl.search_by_id(req.query)
        else:
            r = arxiv_dl.search_top1(req.query)
    except Exception:
        r = None
    if r is None:
        return {"arxiv_title": "", "aid": "", "abstract": ""}
    meta = arxiv_dl.to_metadata(r)
    return {"arxiv_title": meta.get("title", ""), "aid": meta.get("aid", ""),
            "abstract": (meta.get("abstract", "") or "")[:80]}


# ---- import：确认的文档（带 aid）后台导入 ----
def _run_import(task_id: str, docs: List[Dict[str, Any]]):
    """后台线程：逐篇 read_doc_md + ingest_yuque(aid=...) + arxiv 间隔。"""
    from ..agent.tracing import get_tracer
    results = []
    pids = []
    all_books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
    title_map = {}
    for b in all_books:
        for dd in b["docs"]:
            title_map[(b["file"], dd["slug"])] = dd["title"]

    for i, d in enumerate(docs):
        file, slug = d.get("file"), d.get("slug")
        aid = d.get("aid")
        title = title_map.get((file, slug), "")

        if not aid and not title:
            results.append({"slug": slug, "title": title, "skipped": True, "reason": "无 aid 且无标题，跳过"})
            continue

        def on_stage(stage: str, msg: str = "", _t=title):
            _tasks.update_task(task_id, stage=stage, msg=f"{_t[:30]}: {msg}")
        tracer = get_tracer("ingest_yuque", metadata={"slug": slug, "title": title, "aid": aid or ""})
        try:
            md = yuque_lakebook.read_doc_md(settings.yuque_dir / file, slug)
            info = pipeline.ingest_yuque(title, md, slug, on_stage=on_stage, tracer=tracer, aid=aid)
            results.append({"slug": slug, "title": title, **info})
            if info.get("paper_id"):
                pids.append(info["paper_id"])
        except Exception as e:
            results.append({"slug": slug, "title": title, "error": str(e)})
        finally:
            tracer.flush()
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
