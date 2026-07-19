# -*- coding: utf-8 -*-
"""arxiv_dl 标题相似度纯函数测试。"""
from backend.ingest.arxiv_dl import title_match


def test_title_match_identical():
    assert title_match("OV-DETR", "OV-DETR") is True


def test_title_match_ovdetr_vs_mdsdetr_false():
    # 语雀 OV-DETR vs arxiv 命中 MDS-DETR → 重叠低 → False（核心 bug 场景）
    a = "OV-DETR：Open-Vocabulary DETR with Conditional Matching"
    b = "MDS-DETR: DETR with Masked Duplicate Suppressor"
    assert title_match(a, b) is False


def test_title_match_paraphrased_true():
    # 同论文不同措辞，核心词重叠高
    a = "Learning Robust Visual Features without Supervision"
    b = "DINOv2: Learning Robust Visual Features without Supervision"
    assert title_match(a, b) is True


def test_title_match_empty():
    assert title_match("", "") is False
    assert title_match("x", "") is False


def test_title_match_threshold_custom():
    # 阈值 0.9 时 paraphrased 可能 False
    a = "Learning Robust Visual Features without Supervision"
    b = "DINOv2: Learning Robust Visual Features without Supervision"
    assert title_match(a, b, threshold=0.95) is False
