# -*- coding: utf-8 -*-
"""api/notes.py：方法札记 md 管理（文件系统 + front-matter）。

- GET  /api/notes[?limit]   列 notes/*.md（解析 front-matter，按 created 倒序）
- GET  /api/notes/{name}    单篇 {title,tag,trigger_paper_id?,created,content}
- POST /api/notes           {title,tag,trigger_paper_id?,content} → 写文件
- DELETE /api/notes/{name}

front-matter 字段：title / tag / trigger_paper_id? / created。
trigger_title 通过 trigger_paper_id 查 arxiv_papers.title（复用 mysql）。
"""
import re
import time
from datetime import date
from typing import Any, Dict, List, Optional

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import settings
from ..db import mysql

router = APIRouter(prefix="/api/notes", tags=["notes"])


def _safe_name(title: str) -> str:
    base = (title or "").strip().replace(".md", "")
    base = re.sub(r"[^\w一-鿿\-]+", "_", base)[:80] or "note"
    return base + ".md"


_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.S)


def _parse(text: str) -> tuple[Dict[str, Any], str]:
    m = _FM_RE.match(text)
    if not m:
        return {}, text
    try:
        meta = yaml.safe_load(m.group(1)) or {}
    except Exception:
        meta = {}
    return meta, m.group(2)


def _build_front_matter(meta: Dict[str, Any]) -> str:
    return "---\n" + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip() + "\n---\n"


def _trigger_title(pid: Optional[int]) -> Optional[str]:
    if not pid:
        return None
    try:
        row = mysql.get_paper(pid)  # 已存在：SELECT * FROM arxiv_papers，含 title
        return row.get("title") if row else None
    except Exception:
        return None


def _preview(body: str) -> str:
    # 取首段非空、去 markdown 标记
    for line in body.splitlines():
        s = line.strip().lstrip("#").strip()
        if s:
            return s[:80]
    return ""


@router.get("")
def list_notes(limit: int = 0) -> Dict[str, Any]:
    d = settings.notes_dir
    d.mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, Any]] = []
    for p in d.glob("*.md"):
        meta, body = _parse(p.read_text(encoding="utf-8"))
        rows.append({
            "name": p.name,
            "title": meta.get("title", p.stem),
            "tag": meta.get("tag", ""),
            "trigger_paper_id": meta.get("trigger_paper_id"),
            "trigger_title": _trigger_title(meta.get("trigger_paper_id")),
            "created": str(meta.get("created", "")),
            "preview": _preview(body),
        })
    rows.sort(key=lambda r: r["created"], reverse=True)
    if limit > 0:
        rows = rows[:limit]
    return {"notes": rows, "count": len(rows)}


@router.get("/{name}")
def get_note(name: str) -> Dict[str, Any]:
    p = settings.notes_dir / _safe_name(name)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"札记 {name} 不存在")
    meta, body = _parse(p.read_text(encoding="utf-8"))
    return {
        "name": p.name,
        "title": meta.get("title", p.stem),
        "tag": meta.get("tag", ""),
        "trigger_paper_id": meta.get("trigger_paper_id"),
        "trigger_title": _trigger_title(meta.get("trigger_paper_id")),
        "created": str(meta.get("created", "")),
        "content": body,
    }


class SaveReq(BaseModel):
    title: str
    tag: str
    content: str
    trigger_paper_id: Optional[int] = None


@router.post("")
def save_note(req: SaveReq) -> Dict[str, Any]:
    settings.notes_dir.mkdir(parents=True, exist_ok=True)
    name = _safe_name(req.title)
    p = settings.notes_dir / name
    if p.exists():
        name = f"{p.stem}_{int(time.time())}.md"
        p = settings.notes_dir / name
    meta = {
        "title": req.title,
        "tag": req.tag,
        "trigger_paper_id": req.trigger_paper_id,
        "created": date.today().isoformat(),
    }
    p.write_text(_build_front_matter(meta) + (req.content or ""), encoding="utf-8")
    return {"name": p.name}


@router.delete("/{name}")
def delete_note(name: str) -> Dict[str, Any]:
    p = settings.notes_dir / _safe_name(name)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"札记 {name} 不存在")
    p.unlink()
    return {"deleted": True, "name": p.name}
