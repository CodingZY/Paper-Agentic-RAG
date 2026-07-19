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
