# -*- coding: utf-8 -*-
"""yuque_lakebook：tar 读取纯函数测试（合成 lakebook tar，不依赖真实文件）。"""
import io
import json
import tarfile
from pathlib import Path

from backend.ingest import yuque_lakebook

BOOK_ID = "testbook123"
SLUG = "abc123"
TITLE = "Test Paper: A Method"
BODY_HTML = '<div class="lake-content"><p class="ne-p"><strong>思想方法</strong></p><p class="ne-p"><span>正文</span></p></div>'


def _make_lakebook(tmp_path: Path) -> Path:
    """合成一个最小 lakebook tar：$meta.json + <slug>.json。"""
    meta = {"meta": json.dumps({"docs": [{"title": TITLE, "slug": SLUG}]})}
    doc = {"doc": {"body": BODY_HTML}}
    p = tmp_path / "test.lakebook"
    with tarfile.open(p, "w") as tf:
        meta_bytes = json.dumps(meta).encode("utf-8")
        mi = tarfile.TarInfo(f"{BOOK_ID}/$meta.json"); mi.size = len(meta_bytes)
        tf.addfile(mi, io.BytesIO(meta_bytes))
        doc_bytes = json.dumps(doc).encode("utf-8")
        di = tarfile.TarInfo(f"{BOOK_ID}/{SLUG}.json"); di.size = len(doc_bytes)
        tf.addfile(di, io.BytesIO(doc_bytes))
    return p


def test_read_meta_returns_docs(tmp_path):
    p = _make_lakebook(tmp_path)
    docs = yuque_lakebook.read_meta(p)
    assert len(docs) == 1
    assert docs[0]["title"] == TITLE
    assert docs[0]["slug"] == SLUG


def test_read_doc_md(tmp_path):
    p = _make_lakebook(tmp_path)
    md = yuque_lakebook.read_doc_md(p, SLUG)
    assert "# 思想方法" in md
    assert "正文" in md


def test_read_doc_md_missing_slug(tmp_path):
    p = _make_lakebook(tmp_path)
    # 不存在的 slug → 空字符串（不抛）
    assert yuque_lakebook.read_doc_md(p, "nonexistent") == ""


def test_list_lakebooks(tmp_path):
    p = _make_lakebook(tmp_path)
    books = yuque_lakebook.list_lakebooks(tmp_path)
    assert len(books) == 1
    assert books[0]["file"] == "test.lakebook"
    assert books[0]["doc_count"] == 1
