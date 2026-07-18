# -*- coding: utf-8 -*-
"""阶段5 arxiv 模块测试（TEST_PLAN T5.7.1~T5.7.5）：检索下载模块，mock 驱动，不实连 arXiv。

- T5.7.1 build_arxiv_query：LLM 把「用户提问+本地缺口」转 arxiv 查询语法（cat:/ti:/abs:/AND-OR），
      非原话直传；与 query_analyzer 的 year>=当前-3 在 cutoff_years=3 对齐。
- T5.7.2 search_and_download 参数+时间拦截：page_size10/delay3/retries3；SubmittedDate 倒序；
      cutoff_date=now-3*365天；遇早于截止日 break，仅前 N 篇处理。
- T5.7.4 download_pdf_robust 鲁棒下载+残缺清理：第1次 ChunkedEncodingError、第2次成功；3次全失败清理残缺。
- T5.7.5 to_metadata 6 字段 + 入库幂等：title/abstract/authors/date/pdf_url/filename 来自 arxiv API。

文件名约定：后端用 {aid}.pdf（与 case2 入库 + T1.4 filename 去重一致），非旧 src/ 的 YYYY-MM_title.pdf。
search_and_download 返回 arxiv.Result 列表（cutoff 内新论文），供 pipeline.ingest_arxiv_paper 跑完整入库。
运行：
  cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_arxiv_dl.py -v -s
"""
import os
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, MagicMock

import pytest

from backend.ingest import arxiv_dl


# ============================================================
# T5.7.1 build_arxiv_query（LLM 生成 arxiv 检索式）
# ============================================================
def test_t5_7_1_build_arxiv_query_is_search_syntax():
    """LLM 生成 query 含 cat: + ti:/abs: + AND/OR，且不等于用户原话。"""
    q = arxiv_dl.build_arxiv_query(
        "近3年开放词汇目标检测有哪些里程碑论文",
        gap="本地仅命中1篇OVOD论文，不足以覆盖近3年里程碑")
    assert q != "近3年开放词汇目标检测有哪些里程碑论文", "不应原话直传"
    assert "cat:" in q, f"应含分类限定 cat:，实际 {q!r}"
    assert ("ti:" in q) or ("abs:" in q), f"应含 ti:/abs: 字段，实际 {q!r}"
    assert ("AND" in q) or ("OR" in q), f"应含 AND/OR 布尔组合，实际 {q!r}"


# ============================================================
# T5.7.2 search_and_download 参数 + 时间拦截
# ============================================================
def _mk_result(title, published_dt):
    """构造一个 arxiv.Result 的 mock，含 published/pdf_url/title/entry_id。"""
    r = MagicMock()
    r.title = title
    r.published = published_dt
    r.pdf_url = f"https://arxiv.org/pdf/{title[:8]}.pdf"
    r.summary = f"abstract of {title}"
    r.entry_id = f"http://arxiv.org/abs/{title[:8]}v1"
    a = MagicMock(); a.name = "Author Name"
    r.authors = [a]
    return r


def test_t5_7_2_search_and_download_cutoff_break(monkeypatch, tmp_path):
    """cutoff_years=3：结果按 published 倒序，遇早于截止日即 break，仅新论文处理。"""
    now = datetime.now(timezone.utc)
    new1 = _mk_result("NewPaperAlpha", now - timedelta(days=30))      # 30天前 → 新
    new2 = _mk_result("NewPaperBeta", now - timedelta(days=100))     # 100天前 → 新
    old = _mk_result("OldPaperGamma", now - timedelta(days=4 * 365))  # 4年前 → 超 cutoff

    # mock arxiv.Client：记录构造参数；results 按 [new1,new2,old] 倒序
    created = {}
    class FakeClient:
        def __init__(self, **kw):
            created.update(kw)
        def results(self, search):
            for p in [new1, new2, old]:
                yield p
    monkeypatch.setattr(arxiv_dl.arxiv, "Client", FakeClient)

    # mock Search 仅记录 sort 参数
    search_calls = []
    class FakeSearch:
        def __init__(self, **kw):
            search_calls.append(kw)
    monkeypatch.setattr(arxiv_dl.arxiv, "Search", FakeSearch)

    # mock download + ingest（不真下真入库）
    monkeypatch.setattr(arxiv_dl, "download_pdf_robust", lambda url, fp, **kw: True)

    results = arxiv_dl.search_and_download(
        query='cat:cs.CV AND ti:"object detection"', max_results=10,
        cutoff_years=3, output_dir=str(tmp_path))

    # Client 构造参数
    assert created.get("page_size") == 10
    assert created.get("delay_seconds") == 3
    assert created.get("num_retries") == 3
    # Search 按 SubmittedDate 倒序
    assert search_calls, "应构造 arxiv.Search"
    assert "SubmittedDate" in str(search_calls[0].get("sort_by"))

    # 遇 old（4年前，超 cutoff=3年）即 break → 仅处理 new1,new2（cutoff 内）
    titles = [r.title for r in results]
    assert "NewPaperAlpha" in titles and "NewPaperBeta" in titles
    assert "OldPaperGamma" not in titles, "超 cutoff 的论文应被 break 拦截，不处理"


# ============================================================
# T5.7.4 download_pdf_robust 鲁棒下载 + 残缺清理
# ============================================================
def test_t5_7_4_download_retry_then_success(monkeypatch, tmp_path):
    """第1次 ChunkedEncodingError、第2次成功 → 返回 True；指数退避（2→4→8s 被跳过）。"""
    import requests as _req

    sleeps = []
    monkeypatch.setattr(arxiv_dl.time, "sleep", lambda s: sleeps.append(s))

    call = {"n": 0}
    class FakeResp:
        def __init__(self): self.status_code = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self):
            pass
        def iter_content(self, chunk_size=1048576):
            yield b"%PDF-fake-content"
        headers = {"Content-Length": "16"}
    def fake_get(url, **kw):
        call["n"] += 1
        if call["n"] == 1:
            raise _req.exceptions.ChunkedEncodingError("cut")
        # 验证 UA 伪装 + verify=False
        assert kw.get("stream") is True
        assert "Mozilla" in kw.get("headers", {}).get("User-Agent", "")
        assert kw.get("verify") is False
        return FakeResp()
    monkeypatch.setattr(arxiv_dl.requests, "get", fake_get)

    fp = str(tmp_path / "out.pdf")
    ok = arxiv_dl.download_pdf_robust("https://arxiv.org/pdf/x.pdf", fp, max_retries=3)
    assert ok is True, "第2次应成功"
    assert os.path.exists(fp) and os.path.getsize(fp) > 0
    # 失败那次睡了指数退避 2s
    assert sleeps == [2], f"第1次失败应 sleep 2s，实际 {sleeps}"


def test_t5_7_4_download_all_fail_cleans_partial(monkeypatch, tmp_path):
    """3次全失败 → 返回 False；若盘上残留 .part → 自动清理。"""
    import requests as _req
    monkeypatch.setattr(arxiv_dl.time, "sleep", lambda s: None)

    def fake_get(url, **kw):
        raise _req.exceptions.RequestException("boom")
    monkeypatch.setattr(arxiv_dl.requests, "get", fake_get)

    fp = str(tmp_path / "out.pdf")
    ok = arxiv_dl.download_pdf_robust("https://arxiv.org/pdf/x.pdf", fp, max_retries=3)
    assert ok is False
    assert not os.path.exists(fp), "不应留下残缺 PDF"
    assert not os.path.exists(fp + ".part"), ".part 应被清理"


# ============================================================
# T5.7.5 to_metadata 6 字段
# ============================================================
def test_t5_7_5_to_metadata_six_fields():
    """to_metadata 6 字段全部来自 arxiv.Result；filename={aid}.pdf。"""
    r = MagicMock()
    r.entry_id = "http://arxiv.org/abs/2304.07193v2"
    r.title = "DINOv2: Learning Robust Visual Features"
    r.summary = "We study\nself-supervised\nfeatures"
    a = MagicMock(); a.name = "Author A"
    b = MagicMock(); b.name = "Author B"
    r.authors = [a, b]
    r.published = datetime(2023, 4, 3, tzinfo=timezone.utc)
    r.pdf_url = "http://arxiv.org/pdf/2304.07193v2"

    m = arxiv_dl.to_metadata(r)
    # 6 字段（aid + 5 arxiv API 字段 = title/abstract/authors/date/pdf_url/filename）
    assert m["aid"] == "2304.07193"
    assert m["filename"] == "2304.07193.pdf", f"后端约定 {{aid}}.pdf，实际 {m['filename']}"
    assert m["title"] == "DINOv2: Learning Robust Visual Features"
    assert "\n" not in m["abstract"], "abstract 应去换行"
    assert m["abstract"] == "We study self-supervised features"
    assert m["authors"] == ["Author A", "Author B"]
    assert m["date"] == "2023-04"
    assert m["pdf_url"] == "https://arxiv.org/pdf/2304.07193v2", "pdf_url 应 http→https"
