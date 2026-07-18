# -*- coding: utf-8 -*-
"""api/outputs.py：生成的综述/创新/实验设计 md 文档管理（README「输出 md 存 output/，前端可视化管理」）。

- GET  /api/outputs          列 output/*.md [{name, mtime, size}]
- GET  /api/outputs/{name}   单篇内容（raw md）
- POST /api/outputs          保存一段内容为 md（chat「保存为文档」按钮用）
- DELETE /api/outputs/{name} 删除某文档

outputs = 文件系统扫描 output_dir（无 DB 表）。文件名做安全化防路径穿越。
"""
import re
import time
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import settings

router = APIRouter(prefix="/api/outputs", tags=["outputs"])


def _safe_name(name: str) -> str:
    """归一化文件名：仅字母数字中文下划线连字符，强制 .md 后缀，防路径穿越。"""
    base = (name or "").strip().replace(".md", "")
    base = re.sub(r"[^\w一-鿿\-]+", "_", base)[:80] or "output"
    return base + ".md"


@router.get("")
def list_outputs() -> Dict[str, Any]:
    """列 output_dir 下所有 .md（按修改时间倒序）。"""
    out_dir = settings.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    rows: List[Dict[str, Any]] = []
    for p in out_dir.glob("*.md"):
        st = p.stat()
        # 取首行非空、去掉 markdown 标记作预览标题
        title = p.stem
        try:
            with open(p, encoding="utf-8") as f:
                for line in f:
                    s = line.strip().lstrip("#").strip()
                    if s:
                        title = s[:60]
                        break
        except Exception:
            pass
        rows.append({"name": p.name, "title": title, "mtime": int(st.st_mtime),
                     "size": st.st_size})
    rows.sort(key=lambda r: r["mtime"], reverse=True)
    return {"outputs": rows, "count": len(rows)}


@router.get("/{name}")
def get_output(name: str) -> Dict[str, Any]:
    p = settings.output_dir / _safe_name(name)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"文档 {name} 不存在")
    return {"name": p.name, "content": p.read_text(encoding="utf-8")}


class SaveReq(BaseModel):
    title: str
    content: str


@router.post("")
def save_output(req: SaveReq) -> Dict[str, Any]:
    """保存内容为 output/<safe>.md（同名加时间戳防覆盖）。"""
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    name = _safe_name(req.title)
    p = settings.output_dir / name
    if p.exists():
        name = f"{p.stem}_{int(time.time())}.md"
        p = settings.output_dir / name
    p.write_text(req.content or "", encoding="utf-8")
    return {"name": p.name, "size": p.stat().st_size}


@router.delete("/{name}")
def delete_output(name: str) -> Dict[str, Any]:
    p = settings.output_dir / _safe_name(name)
    if not p.exists():
        raise HTTPException(status_code=404, detail=f"文档 {name} 不存在")
    p.unlink()
    return {"deleted": True, "name": p.name}
