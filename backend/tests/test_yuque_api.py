# -*- coding: utf-8 -*-
"""yuque API 接口测试（mock arxiv + mysql，不连真实服务）。"""
import pytest
from unittest.mock import MagicMock

from backend.api import yuque as yuque_api
from backend.ingest import arxiv_dl


def test_scan_imported_mark(monkeypatch):
    """scan 返回的 docs 带 imported 标记（slug 在库且 _is_complete → True）。"""
    # mock lakebook 返回 1 篇
    monkeypatch.setattr(yuque_api.yuque_lakebook, "list_lakebooks",
                        lambda d: [{"file": "b.lakebook", "doc_count": 1,
                                    "docs": [{"title": "T1", "slug": "s1"}]}])
    # mock mysql：s1 已入库 + _is_complete True；s2 不在
    def _get_by_fn(fn):
        return {"id": 100, "filename": fn} if fn == "s1" else None
    monkeypatch.setattr(yuque_api.mysql, "get_paper_by_filename", _get_by_fn)
    monkeypatch.setattr(yuque_api, "_is_complete", lambda pid: pid == 100)

    r = yuque_api.scan()
    docs = r["books"][0]["docs"]
    assert docs[0]["imported"] is True


def test_scan_not_imported(monkeypatch):
    monkeypatch.setattr(yuque_api.yuque_lakebook, "list_lakebooks",
                        lambda d: [{"file": "b.lakebook", "doc_count": 1,
                                    "docs": [{"title": "T1", "slug": "s1"}]}])
    monkeypatch.setattr(yuque_api.mysql, "get_paper_by_filename", lambda fn: None)
    r = yuque_api.scan()
    assert r["books"][0]["docs"][0]["imported"] is False


def test_precheck_matched(monkeypatch):
    """precheck：标题匹配 → matched=True。"""
    monkeypatch.setattr(yuque_api.yuque_lakebook, "read_meta",
                        lambda p: [{"title": "Learning Robust Visual Features without Supervision", "slug": "s1"}])
    fake = MagicMock()
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q: fake)
    monkeypatch.setattr(arxiv_dl, "to_metadata",
                        lambda r: {"aid": "2304.07193", "title": "DINOv2: Learning Robust Visual Features without Supervision",
                                   "abstract": "abs", "authors": [], "date": "2023-04", "pdf_url": "u"})
    monkeypatch.setattr(yuque_api.time, "sleep", lambda s: None)
    req = yuque_api.PrecheckReq(docs=[{"file": "b.lakebook", "slug": "s1"}])
    r = yuque_api.precheck(req)
    assert r["items"][0]["matched"] is True
    assert r["items"][0]["aid"] == "2304.07193"


def test_precheck_not_matched(monkeypatch):
    """precheck：OV-DETR vs MDS-DETR → matched=False。"""
    monkeypatch.setattr(yuque_api.yuque_lakebook, "read_meta",
                        lambda p: [{"title": "OV-DETR：Open-Vocabulary DETR with Conditional Matching", "slug": "s1"}])
    fake = MagicMock()
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q: fake)
    monkeypatch.setattr(arxiv_dl, "to_metadata",
                        lambda r: {"aid": "2605.23507", "title": "MDS-DETR: DETR with Masked Duplicate Suppressor",
                                   "abstract": "abs", "authors": [], "date": "2025-06", "pdf_url": "u"})
    monkeypatch.setattr(yuque_api.time, "sleep", lambda s: None)
    req = yuque_api.PrecheckReq(docs=[{"file": "b.lakebook", "slug": "s1"}])
    r = yuque_api.precheck(req)
    assert r["items"][0]["matched"] is False


def test_precheck_arxiv_not_found(monkeypatch):
    monkeypatch.setattr(yuque_api.yuque_lakebook, "read_meta",
                        lambda p: [{"title": "T1", "slug": "s1"}])
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q: None)
    monkeypatch.setattr(yuque_api.time, "sleep", lambda s: None)
    r = yuque_api.precheck(yuque_api.PrecheckReq(docs=[{"file": "b.lakebook", "slug": "s1"}]))
    it = r["items"][0]
    assert it["matched"] is False
    assert it["aid"] == ""


def test_recheck_by_id(monkeypatch):
    """recheck is_id=True → search_by_id。"""
    fake = MagicMock()
    monkeypatch.setattr(arxiv_dl, "search_by_id", lambda aid: fake)
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q: None)
    monkeypatch.setattr(arxiv_dl, "to_metadata",
                        lambda r: {"aid": "1234.5", "title": "T", "abstract": "a", "authors": [], "date": "", "pdf_url": ""})
    req = yuque_api.RecheckReq(query="1234.5", is_id=True)
    r = yuque_api.recheck(req)
    assert r["aid"] == "1234.5" and r["arxiv_title"] == "T"


def test_recheck_by_name(monkeypatch):
    """recheck is_id=False → search_top1。"""
    fake = MagicMock()
    monkeypatch.setattr(arxiv_dl, "search_by_id", lambda aid: None)
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q: fake)
    monkeypatch.setattr(arxiv_dl, "to_metadata",
                        lambda r: {"aid": "1234.5", "title": "TN", "abstract": "a", "authors": [], "date": "", "pdf_url": ""})
    r = yuque_api.recheck(yuque_api.RecheckReq(query="some name", is_id=False))
    assert r["arxiv_title"] == "TN"


def test_recheck_not_found(monkeypatch):
    """recheck 搜不到 → 空候选（不抛）。"""
    def _by_id(aid):
        raise AssertionError("not found")
    monkeypatch.setattr(arxiv_dl, "search_by_id", _by_id)
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q: None)
    r = yuque_api.recheck(yuque_api.RecheckReq(query="bad", is_id=True))
    assert r["aid"] == "" and r["arxiv_title"] == ""


def test_recheck_by_name_raises_returns_empty(monkeypatch):
    """recheck is_id=False 且 search_top1 抛 AssertionError（限流/503）→ 返回空候选（不抛）。"""
    def _top1_raise(q):
        raise AssertionError("429")
    monkeypatch.setattr(arxiv_dl, "search_top1", _top1_raise)
    # search_by_id 在 is_id=False 分支不被使用
    monkeypatch.setattr(arxiv_dl, "search_by_id", lambda aid: (_ for _ in ()).throw(AssertionError("should not be called")))
    r = yuque_api.recheck(yuque_api.RecheckReq(query="x", is_id=False))
    assert r == {"arxiv_title": "", "aid": "", "abstract": ""}
