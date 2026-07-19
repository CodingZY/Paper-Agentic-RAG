# -*- coding: utf-8 -*-
"""yuque_lakebook.py：.lakebook（语雀 Lakebook 导出，tar 包）读取。

结构（已验）：tar 内 <book_id>/$meta.json + <book_id>/<slug>.json。
$meta.json 的 meta 字段是 JSON string，parse 后含 docs[]（每文档 title + slug）。
文档 <slug>.json 的 doc dict 的 body 字段是 Lake HTML。
内存解压，不落盘。
"""
import json
import tarfile
from pathlib import Path
from typing import Any, Dict, List

from .yuque_parser import html_to_md


def _open_tar(path: Path) -> tarfile.TarFile:
    return tarfile.open(path, "r:*")


def read_meta(path: Path) -> List[Dict[str, Any]]:
    """读 lakebook 的 $meta.json，返回 docs 清单 [{title, slug}]（仅元数据，快）。"""
    with _open_tar(path) as tf:
        member = next(m for m in tf.getnames() if m.endswith("$meta.json"))
        raw = json.loads(tf.extractfile(member).read())
        meta_field = raw.get("meta", "{}")
        inner = json.loads(meta_field) if isinstance(meta_field, str) else meta_field
        docs = inner.get("docs") or []
        return [{"title": d.get("title", ""), "slug": d.get("slug", "")}
                for d in docs if isinstance(d, dict)]


def read_doc_md(path: Path, slug: str) -> str:
    """读单文档 Lake HTML → md。slug 不存在 → 空字符串。"""
    with _open_tar(path) as tf:
        member = next((m for m in tf.getnames() if m.endswith(f"/{slug}.json")), None)
        if member is None:
            return ""
        raw = json.loads(tf.extractfile(member).read())
        doc = raw.get("doc") or {}
        if isinstance(doc, str):
            try:
                doc = json.loads(doc)
            except Exception:
                return ""
        body = doc.get("body") or ""
        return html_to_md(body)


def list_lakebooks(dir_path: Path) -> List[Dict[str, Any]]:
    """扫目录下所有 .lakebook，返回 [{file, doc_count, docs:[{title,slug}]}]。"""
    out: List[Dict[str, Any]] = []
    d = Path(dir_path)
    if not d.exists():
        return out
    for p in sorted(d.glob("*.lakebook")):
        try:
            docs = read_meta(p)
            out.append({"file": p.name, "doc_count": len(docs), "docs": docs})
        except Exception:
            out.append({"file": p.name, "doc_count": 0, "docs": [], "error": "read_meta 失败"})
    return out
