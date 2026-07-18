# -*- coding: utf-8 -*-
"""阶段1 测试（TEST_PLAN T1.1~T1.6）：解析 + 分块 + 入库去重 + abstract 提取。

- T1.1 PDF 走 MinerU → DataFrame 四列非空，type ⊆ {text,image,table}；md+图片物化
- T1.2 MD 跳过 MinerU，直接进入分块
- T1.3 面包屑分块入库：chunk_index 连续从0起、path 非空、tokens JSON 数组、qdrant_point_id 暂空
- T1.4 入库去重（幂等跳过，管线级）：已存在论文重复入库 → 跳过 parse/LLM/chunk
- T1.5 图片物化 + connect_to 指向真实文件
- T1.6 本地上传提取 abstract/title（abstract 来源）

说明：
- PDF 解析走真实 MinerU（~3min），session 级 fixture 只解析一次，T1.1/T1.3/T1.5/T1.6 共用。
- DB 测试用专用测试文件名 TEST_Stage1_*，不污染已有的 51 篇真实论文；用例结束级联删除。
"""
from pathlib import Path

import pytest
import pandas as pd

from backend.ingest import parser, chunker
from backend.db import mysql
from backend.config import settings

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PROCAL_PDF = FIXTURES / "ProCal.pdf"
NOTES_MD = FIXTURES / "notes.md"
TEST_FILENAME = "TEST_Stage1_ProCal.pdf"  # 专用测试文件名，避免污染真实数据


def _cleanup(*filenames):
    """级联删除测试论文（按 filename）。"""
    for fn in filenames:
        p = mysql.get_paper_by_filename(fn)
        if p:
            mysql.delete_paper(p["id"])


# ---------- session 级：真实 MinerU 解析一次 ----------
@pytest.fixture(scope="session")
def procal_df():
    """真实调 MinerU 解析 ProCal.pdf，返回 DataFrame（多用例共用，只解析一次）。"""
    df = parser.parse_pdf(PROCAL_PDF, save_md=True)
    return df


# ============================================================
# T1.1 PDF 走 MinerU
# ============================================================
def test_t1_1_pdf_via_mineru(procal_df):
    df = procal_df
    # 四列存在
    assert list(df.columns) == ["content", "path", "page_nums", "type"]
    # 非空
    assert len(df) > 0
    assert df["content"].str.len().min() > 0
    assert df["path"].str.len().min() > 0
    assert df["page_nums"].str.len().min() > 0
    assert df["type"].str.len().min() > 0
    # type 取值 ⊆ {text, image, table}
    assert set(df["type"].unique()) <= {"text", "image", "table"}
    # 至少出现 table/image 之一，证明富文本块被解析
    assert {"table", "image"} & set(df["type"].unique()), "应至少解析出 table 或 image 块"


# ============================================================
# T1.2 MD 跳过 MinerU
# ============================================================
def test_t1_2_md_skips_mineru(monkeypatch):
    called = {"n": 0}

    def _boom(*a, **k):
        called["n"] += 1
        raise AssertionError("MD/TXT 不应调用 MinerU")

    monkeypatch.setattr(parser, "mineru_parse", _boom)
    df = parser.parse_md_txt(NOTES_MD)  # 若误调 MinerU 会抛错

    assert called["n"] == 0
    assert len(df) > 0
    assert set(df["type"].unique()) <= {"text"}  # 纯文本笔记
    assert df["path"].str.len().min() > 0         # 标题面包屑非空


# ============================================================
# T1.3 面包屑分块入库
# ============================================================
@pytest.fixture
def test_paper():
    """建一篇测试论文，用例结束级联删除（连带 chunks）。"""
    rec = mysql.insert_paper(filename=TEST_FILENAME, title="Test Stage1 Paper")
    paper_id = rec["id"]
    yield paper_id
    mysql.delete_paper(paper_id)  # ON DELETE CASCADE 清 chunks


def test_t1_3_chunk_and_store(procal_df, test_paper):
    paper_id = test_paper
    n = chunker.chunk_and_store(procal_df, paper_id)
    assert n > 0, "应至少切出 1 个 chunk"

    chunks = mysql.get_chunks(paper_id)
    assert len(chunks) == n

    # chunk_index 连续且从 0 开始
    idxs = [c["chunk_index"] for c in chunks]
    assert idxs == list(range(len(chunks))), "chunk_index 应连续从 0 起"

    # path 非空（面包屑）
    assert all(c["path"] for c in chunks)

    # tokens 为 JSON 数组（list）
    assert all(isinstance(c["tokens"], list) for c in chunks)
    assert any(len(c["tokens"]) > 0 for c in chunks), "应至少有一个 chunk 分词非空"

    # qdrant_point_id 阶段2 回填，此阶段为空
    assert all(c["qdrant_point_id"] in (None, "") for c in chunks)

    # type 合法
    assert all(c["type"] in ("text", "image", "table") for c in chunks)


# ============================================================
# T1.4 入库去重（幂等跳过，管线级）
# ============================================================
def test_t1_4_ingest_dedup_skip(monkeypatch, procal_df):
    """已存在论文重复入库 → 跳过 parse/LLM/chunk，返回已有 paper_id。"""
    fn = "TEST_Stage1_Dedup.pdf"
    _cleanup(fn)
    try:
        # 1) 首次入库（走完整管线：建论文 + 分块）
        r1 = chunker.ingest_document(PROCAL_PDF, filename=fn,
                                     title="Dedup Paper", abstract="abs")
        assert r1["skipped"] is False
        paper_id = r1["paper_id"]
        assert r1["chunks"] > 0
        chunks1 = mysql.get_chunks(paper_id)
        assert len(chunks1) == r1["chunks"]

        # 2) 重复入库同一 filename：应跳过，且不调 parse_file
        parse_called = {"n": 0}
        def _boom(*a, **k):
            parse_called["n"] += 1
            raise AssertionError("去重命中不应再调 parse_file")
        monkeypatch.setattr(parser, "parse_file", _boom)
        r2 = chunker.ingest_document(PROCAL_PDF, filename=fn,
                                     title="Dedup Paper", abstract="abs")
        assert r2["skipped"] is True
        assert r2["paper_id"] == paper_id
        assert parse_called["n"] == 0

        # 3) 不产生重复 chunk、不新增论文、chunk_index 未重置
        chunks2 = mysql.get_chunks(paper_id)
        assert len(chunks2) == len(chunks1), "重复入库不应产生重复 chunk"
        assert [c["chunk_index"] for c in chunks2] == list(range(len(chunks2)))
        assert r2["chunks"] == 0  # skipped 时不分块
    finally:
        _cleanup(fn)


def test_t1_4b_title_dedup_arxiv():
    """arxiv 来源额外按 title 兜底去重：title 命中即跳过（即使 filename 不同）。"""
    fn_a = "TEST_Stage1_TitleDedup_a.pdf"
    fn_b = "TEST_Stage1_TitleDedup_b.pdf"
    title = "OVOD Same Title Dedup Test"
    _cleanup(fn_a, fn_b)
    try:
        # 先造一条已有论文（title 命中目标）
        rec = mysql.insert_paper(filename=fn_a, title=title, abstract="a")
        pid_a = rec["id"]
        # 用不同 filename 但相同 title 尝试入库 → 应命中 title 去重
        r = chunker.ingest_document(PROCAL_PDF, filename=fn_b, title=title,
                                    source="arxiv", abstract="b")
        assert r["skipped"] is True
        assert r["paper_id"] == pid_a
        # 不应新建 fn_b 记录
        assert mysql.get_paper_by_filename(fn_b) is None
    finally:
        _cleanup(fn_a, fn_b)


# ============================================================
# T1.5 图片物化 + connect_to 指向真实文件
# ============================================================
def test_t1_5_images_materialized(procal_df):
    # parse_pdf 已把图片物化到 paper_md/ProCal/images/
    img_dir = settings.paper_md_dir / "ProCal" / "images"
    assert img_dir.is_dir(), f"图片目录未创建: {img_dir}"
    files = list(img_dir.glob("*.jpg")) + list(img_dir.glob("*.png"))
    assert len(files) > 0, "未物化任何图片"
    for f in files:
        assert f.stat().st_size > 100, f"图片为空: {f.name}"

    # connect_to 引用应指向真实文件（去掉 images/ 前缀后落盘存在）
    rows = chunker.chunk_dataframe(procal_df, paper_id=0, child_size=384)
    refs = set()
    for r in rows:
        for c in (r.get("connect_to") or []):
            refs.add(c.removeprefix("images/"))
    assert refs, "应至少有一个 chunk 引用图片"
    missing = [r for r in refs if not (img_dir / r).exists()]
    assert not missing, f"connect_to 指向不存在的图片: {missing[:5]}"


# ============================================================
# T1.6 本地上传提取 abstract/title（abstract 来源）
# ============================================================
# ============================================================
# T1.5b chart 块渲染为图片（回归：MinerU 把复杂图标为 type=chart，带 img_path 无 text）
# ============================================================
def test_t1_5b_chart_block_renders_image():
    """MinerU 把注意力可视化等复杂图标为 type=chart（带 img_path、text 为空），
    应与 image 块一致渲染为 ![](img_path)；否则图片引用丢失、connect_to 漏图。

    回归 1706.03762（Attention Is All You Need）：md 有 5 处 ![](images 但 connect_to 只 3 个——
    Figure 3/5 是 chart 块，被误判为 text 路径读取空 text 而丢弃。
    """
    blocks = [
        {"type": "image", "img_path": "images/fig1.jpg",
         "image_caption": ["Figure 1: architecture"], "page_idx": 0},
        {"type": "text", "text_level": 1, "text": "Attention Visualizations", "page_idx": 9},
        {"type": "chart", "img_path": "images/fig3.jpg", "page_idx": 9},
    ]
    rows = parser._sections_from_blocks(blocks)
    content = "\n\n".join(r["content"] for r in rows)
    # image 块与 chart 块都应渲染出 ![](img_path)
    assert "images/fig1.jpg" in content, "image 块图片应渲染进 content"
    assert "images/fig3.jpg" in content, "chart 块图片应渲染进 content（不应丢失）"

    # 经 chunk_dataframe 后 connect_to 应含 chart 的图
    df = pd.DataFrame(rows, columns=["content", "path", "page_nums", "type"])
    chunks = chunker.chunk_dataframe(df, paper_id=0)
    refs = []
    for c in chunks:
        refs.extend(c.get("connect_to") or [])
    assert "images/fig3.jpg" in refs, "chart 图片应进 connect_to"


def test_t1_6_extract_title_abstract(procal_df):
    """从解析 DataFrame 提取 title（一级标题）/abstract（Abstract 段）。"""
    meta = parser.extract_title_abstract(procal_df)
    # title 非空：ProCal 首标题
    assert meta["title"], "title 应非空"
    assert "ProCal" in meta["title"]
    # abstract 非空：ProCal 有 Abstract 段
    assert meta["abstract"], "abstract 应非空"
    assert len(meta["abstract"]) > 30


def test_t1_6_ingest_local_stores_abstract():
    """本地上传走 ingest_document(source='local')：abstract/title 提取后入 arxiv_papers。"""
    fn = "TEST_Stage1_Abstract.pdf"
    _cleanup(fn)
    try:
        r = chunker.ingest_document(PROCAL_PDF, filename=fn, source="local")
        assert r["skipped"] is False
        paper = mysql.get_paper(r["paper_id"])
        assert paper["title"], "arxiv_papers.title 应非空"
        assert paper["abstract"], "arxiv_papers.abstract 应非空（从 md 提取）"
        assert (paper["pdf_url"] or "").startswith("local://")
    finally:
        _cleanup(fn)
