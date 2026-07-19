# -*- coding: utf-8 -*-
"""ingest_yuque 流程测试（mock arxiv + LLM，不连真实服务）。"""
import pytest
from unittest.mock import MagicMock

from backend.ingest import pipeline, arxiv_dl
from backend.db import mysql


MD_TEXT = "# 思想方法\n\n核心方法是对比学习。\n\n# 实验\n\n在 COCO 上取得 40 mAP。"
TITLE = "Test Paper: A Method"
SLUG = "testslug_yuque_e2e"


def test_ingest_yuque_search_not_found(monkeypatch):
    """arxiv 搜不到 → skipped，不入库。"""
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q, max_results=1: None)
    r = pipeline.ingest_yuque(TITLE, MD_TEXT, SLUG)
    assert r["skipped"] is True
    assert "arxiv" in r.get("reason", "").lower() or "未找到" in r.get("reason", "")
    assert mysql.get_paper_by_filename(SLUG) is None


def test_ingest_yuque_full_flow(monkeypatch):
    """搜到 → 全流程入库（arxiv_papers + chunks + report + node + 向量）。mock LLM + embed。"""
    # mock arxiv search_top1 返回 fake result，to_metadata 走 mock
    fake_result = MagicMock()
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q, max_results=1: fake_result)
    monkeypatch.setattr(arxiv_dl, "to_metadata", lambda r: {
        "aid": "1234.5678", "filename": "1234.5678.pdf", "title": TITLE,
        "abstract": "A test paper about contrastive learning.",
        "authors": ["Author A"], "date": "2023-04",
        "pdf_url": "https://arxiv.org/pdf/1234.5678",
    })
    # mock LLM 报告 + keywords/entities
    from backend.ingest.metadata import AnalysisReport, KeywordsEntities
    monkeypatch.setattr(pipeline.metadata, "generate_report",
                       lambda md: AnalysisReport(research_question="motivation",
                                                 solved_problem="problem", core_method="contrastive",
                                                 datasets_used="COCO", limitations="none",
                                                 experimental_results="40 mAP", key_conclusions="good"))
    monkeypatch.setattr(pipeline.metadata, "extract_keywords_entities",
                       lambda ab: KeywordsEntities(keywords=["contrastive", "COCO"],
                                                    entities=[{"name": "CLIP", "type": "method"}]))
    # mock embed（不连真网关）
    monkeypatch.setattr(pipeline.embed, "embed_chunks", lambda pid, chunks=None: 0)
    monkeypatch.setattr(pipeline.embed, "embed_abstract", lambda pid, meta: "pid")
    # mock build_graph（不真建边）
    monkeypatch.setattr(pipeline, "build_graph", lambda pids, **kw: 0)
    monkeypatch.setattr(pipeline.qdrant, "ensure_collections", lambda: None)

    r = pipeline.ingest_yuque(TITLE, MD_TEXT, SLUG)
    try:
        assert r["skipped"] is False
        assert r["paper_id"] > 0
        # arxiv_papers 入库（filename=slug）
        p = mysql.get_paper_by_filename(SLUG)
        assert p is not None
        assert p["title"] == TITLE
        assert "contrastive" in (p.get("abstract") or "")
        # 有 chunk
        assert len(mysql.get_chunks(r["paper_id"])) > 0
        # 有报告 + node
        assert mysql.get_report(r["paper_id"]) is not None
        assert mysql.get_graph_node(r["paper_id"]) is not None
    finally:
        # 清理：删该论文（级联）
        if mysql.get_paper_by_filename(SLUG):
            from backend.db import qdrant
            try:
                qdrant.delete_chunk_points([c["qdrant_point_id"] for c in mysql.get_chunks(r["paper_id"]) if c.get("qdrant_point_id")])
            except Exception:
                pass
            try:
                qdrant.delete_abstract_point(r["paper_id"])
            except Exception:
                pass
            mysql.delete_paper(r["paper_id"])


def test_ingest_yuque_with_aid_uses_search_by_id(monkeypatch):
    """aid 给定 → 用 search_by_id 精确取元数据（不再用标题搜）。"""
    calls = {"by_id": 0, "top1": 0}
    fake_result = MagicMock()
    def _by_id(aid):
        calls["by_id"] += 1
        return fake_result
    def _top1(q, max_results=1):
        calls["top1"] += 1
        return fake_result
    monkeypatch.setattr(arxiv_dl, "search_by_id", _by_id)
    monkeypatch.setattr(arxiv_dl, "search_top1", _top1)
    monkeypatch.setattr(arxiv_dl, "to_metadata", lambda r: {
        "aid": "9999.9999", "filename": "9999.9999.pdf", "title": TITLE,
        "abstract": "aid paper abstract", "authors": ["A"], "date": "2024-01",
        "pdf_url": "https://arxiv.org/pdf/9999.9999",
    })
    from backend.ingest.metadata import AnalysisReport, KeywordsEntities
    monkeypatch.setattr(pipeline.metadata, "generate_report",
                       lambda md: AnalysisReport(research_question="q", solved_problem="p",
                                                 core_method="m", datasets_used="d", limitations="l",
                                                 experimental_results="e", key_conclusions="c"))
    monkeypatch.setattr(pipeline.metadata, "extract_keywords_entities",
                       lambda ab: KeywordsEntities(keywords=[], entities=[]))
    monkeypatch.setattr(pipeline.embed, "embed_chunks", lambda pid, chunks=None: 0)
    monkeypatch.setattr(pipeline.embed, "embed_abstract", lambda pid, meta: "pid")
    monkeypatch.setattr(pipeline, "build_graph", lambda pids, **kw: 0)
    monkeypatch.setattr(pipeline.qdrant, "ensure_collections", lambda: None)

    r = pipeline.ingest_yuque(TITLE, MD_TEXT, SLUG + "_aid", aid="9999.9999")
    try:
        assert r["skipped"] is False
        assert calls["by_id"] == 1 and calls["top1"] == 0   # 用了 search_by_id，没调 top1
    finally:
        if mysql.get_paper_by_filename(SLUG + "_aid"):
            from backend.db import qdrant
            try: qdrant.delete_chunk_points([c["qdrant_point_id"] for c in mysql.get_chunks(r["paper_id"]) if c.get("qdrant_point_id")])
            except Exception: pass
            try: qdrant.delete_abstract_point(r["paper_id"])
            except Exception: pass
            mysql.delete_paper(r["paper_id"])


def test_ingest_yuque_search_top1_raises_skips(monkeypatch):
    """search_top1 抛 AssertionError（限流/503）→ skipped=True，不崩，不入库。"""
    def _top1_raise(q, max_results=1):
        raise AssertionError("429")
    monkeypatch.setattr(arxiv_dl, "search_top1", _top1_raise)
    r = pipeline.ingest_yuque(TITLE, MD_TEXT, SLUG)
    assert r["skipped"] is True
    assert mysql.get_paper_by_filename(SLUG) is None


def test_ingest_yuque_idempotent_skip(monkeypatch):
    """slug 已完整入库（_is_complete=True）→ skipped=True，reason=已完整入库，且不调 arxiv 搜。"""
    IDEM_SLUG = SLUG + "_idem"
    rec = mysql.insert_paper(filename=IDEM_SLUG, title=TITLE, abstract="abs",
                             authors=["A"], date="2024-01", pdf_url="https://arxiv.org/x")
    pid = rec["id"]
    # 让 _is_complete 对该 pid 返回 True（无真实 chunk/report/node）
    monkeypatch.setattr(pipeline, "_is_complete", lambda p: True)
    # 证明 arxiv 搜未被调到：都改成抛错
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q, max_results=1: (_ for _ in ()).throw(AssertionError("should not be called")))
    monkeypatch.setattr(arxiv_dl, "search_by_id", lambda aid: (_ for _ in ()).throw(AssertionError("should not be called")))
    try:
        r = pipeline.ingest_yuque(TITLE, MD_TEXT, IDEM_SLUG)
        assert r["skipped"] is True
        assert r["reason"] == "已完整入库"
        assert r["paper_id"] == pid
    finally:
        from backend.db import qdrant
        try: qdrant.delete_chunk_points([c["qdrant_point_id"] for c in mysql.get_chunks(pid) if c.get("qdrant_point_id")])
        except Exception: pass
        try: qdrant.delete_abstract_point(pid)
        except Exception: pass
        if mysql.get_paper_by_filename(IDEM_SLUG):
            mysql.delete_paper(pid)

