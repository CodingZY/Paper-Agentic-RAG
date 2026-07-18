# -*- coding: utf-8 -*-
"""api/_tasks.py：轻量内存任务追踪（上传/arxiv 下载等慢任务异步化，TEST_PLAN T6.2/T6.4）。

设计：POST 触发 → 立即返回 task_id；前端轮询 GET /api/tasks/{task_id} 取状态机阶段。
- 状态机（T6.2）：queued → (downloading/parsing/analyzing/chunking/embedding) → done / failed。
- T6.4 超时兜底：updated_at 时间戳供前端判「5min 无更新→任务可能卡住，可重试」。

仅进程内、非持久（重启丢失）—— 个人单机本地用，够用；不做 DB 持久化。
"""
import threading
import time
import uuid
from typing import Any, Dict, Optional

_tasks: Dict[str, Dict[str, Any]] = {}
_lock = threading.Lock()


def create_task(kind: str, label: str = "") -> str:
    """新建任务，返回 task_id。初始 status=queued。"""
    tid = uuid.uuid4().hex
    now = time.time()
    with _lock:
        _tasks[tid] = {
            "task_id": tid, "kind": kind, "label": label,
            "status": "queued", "stage": "queued", "msg": "",
            "paper_ids": [], "results": [],
            "error": None,
            "created_at": now, "updated_at": now, "finished_at": None,
        }
    return tid


def update_task(task_id: str, *, status: Optional[str] = None,
                stage: Optional[str] = None, msg: Optional[str] = None,
                paper_ids: Optional[list] = None, results: Optional[list] = None,
                error: Optional[str] = None) -> None:
    """增量更新任务字段（自动刷新 updated_at；status∈done/failed 时记 finished_at）。"""
    with _lock:
        t = _tasks.get(task_id)
        if t is None:
            return
        if status is not None:
            t["status"] = status
        if stage is not None:
            t["stage"] = stage
        if msg is not None:
            t["msg"] = msg
        if paper_ids is not None:
            t["paper_ids"] = paper_ids
        if results is not None:
            t["results"] = results
        if error is not None:
            t["error"] = error
        t["updated_at"] = time.time()
        if status in ("done", "failed") and t["finished_at"] is None:
            t["finished_at"] = time.time()


def get_task(task_id: str) -> Optional[Dict[str, Any]]:
    with _lock:
        t = _tasks.get(task_id)
        return dict(t) if t else None


def start_thread(target, args=(), kwargs=None) -> threading.Thread:
    """起 daemon 线程跑慢任务（不阻塞 HTTP 响应）。"""
    th = threading.Thread(target=target, args=args, kwargs=kwargs or {}, daemon=True)
    th.start()
    return th
