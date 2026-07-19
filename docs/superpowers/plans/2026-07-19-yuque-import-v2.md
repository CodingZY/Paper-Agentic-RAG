# 语雀导入 v2（人工确认匹配 + 体验优化）实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 修复语雀导入标题匹配错配（OV-DETR 被搜成 MDS-DETR），改两阶段导入（预检匹配→弹窗人工确认/纠错→导入），并优化体验（按 .lakebook 层级展示、已导入禁用、弹窗化进度）。

**Architecture:** 后端加 `normalize_title/title_match` 工具 + `precheck`/`recheck` 接口，`import` 改用确认的 aid 精确搜；`ingest_yuque` 加 `aid` 参数优先 `search_by_id`；前端 YuqueView 页面加载即按 lakebook 展示，预检弹窗列匹配对比、不符可输 id/名字重搜，确认导入走弹窗进度。

**Tech Stack:** Python 3.10（conda `agent_env`，`D:/Anaconda3/envs/agent_env/python.exe`）、FastAPI、Vue3+Vite+Element Plus、pytest。

**分支：** `develop-yuque-import`（已有 v1）。所有 commit 在此分支。

## Global Constraints

- 测试命令前缀：`cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest <file> -v`（conftest autouse 锁 TRACER_BACKEND=inprocess）。
- `.env`/`yueque/` 已在 `.gitignore`，绝不 commit。
- `arxiv_dl.search_by_id(aid)` **搜不到抛 `AssertionError`（不返回 None）**，所有调用处须 `try/except (AssertionError, Exception)` 包，搜不到当 None。
- `arxiv_dl.search_top1(query)` 搜不到返回 None。
- `arxiv_dl.to_metadata(result)` 返回 `{aid,filename,title,abstract,authors,date,pdf_url}`。
- commit 末尾加 `Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>`。
- 前端 `postJson(path, body)` 返回解析后 JSON，非 ok 抛 Error。

---

## File Structure

- **Modify** `backend/ingest/arxiv_dl.py` — 加 `normalize_title`/`title_match` 工具。
- **Create** `backend/tests/test_arxiv_title_match.py` — 标题相似度纯函数测试。
- **Modify** `backend/ingest/pipeline.py` — `ingest_yuque` 加 `aid` 参数（优先 `search_by_id`）。
- **Modify** `backend/api/yuque.py` — 加 `precheck`/`recheck` 接口；`scan` 加 `imported` 标记；`import` 改用 aid。
- **Modify** `backend/tests/test_yuque_ingest.py` — 加 aid 路径测试。
- **Create** `backend/tests/test_yuque_api.py` — precheck/recheck/import/scan-imported 接口测试（mock）。
- **Modify** `frontend/src/api/yuque.ts` — 加 precheck/recheck，import 带 aid，scan 返回 imported。
- **Modify** `frontend/src/views/YuqueView.vue` — 页面加载即展示 + 预检弹窗 + 确认导入弹窗。

---

## Task 1: 标题相似度工具

**Files:**
- Modify: `backend/ingest/arxiv_dl.py`（末尾加 `normalize_title`/`title_match`）
- Test: `backend/tests/test_arxiv_title_match.py`

**Interfaces:**
- Produces: `normalize_title(t: str) -> str`（去标点/空格/小写/冒号后内容）、`title_match(a: str, b: str, threshold: float = 0.6) -> bool`（归一化 token 重叠率 ≥ threshold）。

- [ ] **Step 1: 写失败测试 `test_arxiv_title_match.py`**

```python
# -*- coding: utf-8 -*-
"""arxiv_dl 标题相似度纯函数测试。"""
from backend.ingest.arxiv_dl import normalize_title, title_match


def test_normalize_title_strips_punct_case_space():
    assert normalize_title("OV-DETR：Open-Vocabulary DETR with Conditional Matching") == \
        "ovdetropenvocabularydetrwithconditionalmatching"


def test_normalize_title_colon_and_punct():
    # 冒号、连字符、空格全去
    assert normalize_title("A: B-C") == "abc"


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
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_arxiv_title_match.py -v`
Expected: FAIL（`ImportError: cannot import name 'normalize_title'`）

- [ ] **Step 3: 在 `backend/ingest/arxiv_dl.py` 末尾加工具**

```python
# ============================================================
# 标题相似度（v2：预检匹配校验，防 arxiv 相关性检索错配）
# ============================================================
import re as _re


def normalize_title(t: str) -> str:
    """标题归一化：去所有非字母数字字符 + 小写。如 'OV-DETR：Open-Vocab' → 'ovdetropenvocab'。"""
    if not t:
        return ""
    return _re.sub(r"[^A-Za-z0-9]", "", t).lower()


def title_match(a: str, b: str, threshold: float = 0.6) -> bool:
    """归一化 token 重叠率 ≥ threshold 算匹配。

    token = 归一化后按大小写边界/常见词长切的粗粒度 token（这里用归一化字符串的
    字符级 ngram 过粗，改用：归一化后按英文原词切分再归一化比较）。
    实现：取原标题的英文单词（[A-Za-z]+），小写，集合化；重叠率 = |A∩B|/|A∪B|（Jaccard）。
    """
    if not a or not b:
        return False
    ta = set(w.lower() for w in _re.findall(r"[A-Za-z]+", a) if len(w) >= 2)
    tb = set(w.lower() for w in _re.findall(r"[A-Za-z]+", b) if len(w) >= 2)
    if not ta or not tb:
        return False
    inter = ta & tb
    union = ta | tb
    return (len(inter) / len(union)) >= threshold
```

注：`import re` 已在文件顶部（arxiv_dl.py 第 9 行 `import re`），这里用 `_re` 别名避免与顶部冲突；实际顶部已有 `import re`，可直接用 `re`，把上面 `_re` 全替换为 `re`。

- [ ] **Step 4: 运行确认通过**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_arxiv_title_match.py -v`
Expected: 7 PASS

- [ ] **Step 5: Commit**

```bash
git add backend/ingest/arxiv_dl.py backend/tests/test_arxiv_title_match.py
git commit -m "feat(yuque-v2): 标题相似度工具 normalize_title/title_match

Jaccard 词重叠率≥0.6 算匹配；OV-DETR vs MDS-DETR → False（修复错配判定基础）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 2: ingest_yuque 加 aid 参数

**Files:**
- Modify: `backend/ingest/pipeline.py::ingest_yuque`
- Modify: `backend/tests/test_yuque_ingest.py`（加 aid 路径测试）

**Interfaces:**
- Consumes: `arxiv_dl.search_by_id(aid)`（搜不到抛 AssertionError）、`arxiv_dl.search_top1(title)`、`arxiv_dl.to_metadata`。
- Produces: `ingest_yuque(title, md_text, slug, on_stage=None, tracer=None, aid=None)` —— aid 优先用 `search_by_id` 精确取，None 回退 `search_top1(title)`。

- [ ] **Step 1: 改 `test_yuque_ingest.py` 加 aid 路径测试**

在 `test_yuque_ingest.py` 末尾追加：
```python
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
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_ingest.py::test_ingest_yuque_with_aid_uses_search_by_id -v`
Expected: FAIL（`ingest_yuque() got an unexpected keyword argument 'aid'`）

- [ ] **Step 3: 改 `pipeline.py::ingest_yuque` 签名 + arxiv 搜逻辑**

把 `ingest_yuque` 签名和 arxiv 搜段改为（找到现有的 `def ingest_yuque(title: str, md_text: str, slug: str, on_stage: Optional[Callable[[str, str], None]] = None, tracer=None)` 行）：

签名改：
```python
def ingest_yuque(title: str, md_text: str, slug: str,
                 on_stage: Optional[Callable[[str, str], None]] = None,
                 tracer=None,
                 aid: Optional[str] = None) -> Dict[str, Any]:
    """语雀笔记 → 论文入库：arxiv 搜元数据（不下载PDF/不MinerU）+ 语雀md当正文。

    :param aid: 给定则用 search_by_id 精确取（确认后的最终匹配），None 则用 search_top1(title)。
    """
```

把 arxiv 搜段（现有 `result = arxiv_dl.search_top1(title)` 那段）改为：
```python
    # ---- arxiv 搜元数据（aid 优先精确搜，None 回退标题搜）----
    _stage("arxiv_search", f"arxiv 搜索: {aid or title}")
    sp = _span("arxiv_search")
    try:
        if aid:
            try:
                result = arxiv_dl.search_by_id(aid)
            except (AssertionError, Exception) as e:
                logger.warning("ingest_yuque search_by_id(%s) 失败: %s", aid, e)
                result = None
        else:
            result = arxiv_dl.search_top1(title)
    finally:
        if sp:
            sp.finish()
    if result is None:
        _stage("skipped", "arxiv 未找到该论文")
        if tracer is not None:
            sp = tracer.span("skip"); sp.record(skipped=True, reason="arxiv_not_found"); sp.finish()
        return {"paper_id": None, "slug": slug, "skipped": True, "reason": "arxiv 未找到"}
    meta = arxiv_dl.to_metadata(result)
```

- [ ] **Step 4: 运行确认通过 + 回归**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_ingest.py -v`
Expected: 3 PASS（原 2 + aid 新 1）

- [ ] **Step 5: Commit**

```bash
git add backend/ingest/pipeline.py backend/tests/test_yuque_ingest.py
git commit -m "feat(yuque-v2): ingest_yuque 加 aid 参数（优先 search_by_id 精确取）

确认导入用最终 aid 精确搜，避免二次错配；None 回退标题搜兼容

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 3: 后端 API（scan imported + precheck + recheck + import aid）

**Files:**
- Modify: `backend/api/yuque.py`
- Create: `backend/tests/test_yuque_api.py`

**Interfaces:**
- Consumes: `arxiv_dl.search_top1`/`search_by_id`/`to_metadata`/`title_match`、`yuque_lakebook`、`pipeline.ingest_yuque`、`mysql.get_paper_by_filename`/`_is_complete`、`_tasks`、`get_tracer`。
- Produces: `POST /api/yuque/scan`（docs 加 `imported`）、`POST /api/yuque/precheck`、`POST /api/yuque/recheck`、`POST /api/yuque/import`（docs 加 `aid`）。

- [ ] **Step 1: 写失败测试 `test_yuque_api.py`**

```python
# -*- coding: utf-8 -*-
"""yuque API 接口测试（mock arxiv + mysql，不连真实服务）。"""
import pytest
from unittest.mock import MagicMock

from backend.api import yuque as yuque_api
from backend.ingest import arxiv_dl


def _fake_result(title="T", aid="1234.5678"):
    r = MagicMock()
    return r


class PrecheckReq:
    docs: list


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
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_api.py -v`
Expected: FAIL（`AttributeError: module ... has no attribute 'precheck'/'recheck'/'PrecheckReq'/'RecheckReq'`、scan docs 无 imported）

- [ ] **Step 3: 改 `backend/api/yuque.py` 全文**

```python
# -*- coding: utf-8 -*-
"""api/yuque.py：语雀 Lakebook 导入接口（v2：预检匹配 + 人工确认纠错）。

- POST /api/yuque/scan     列 lakebook 文档（含 imported 标记）
- POST /api/yuque/precheck 对勾选文档 arxiv 搜 + 标题校验，返回匹配对比（不入库）
- POST /api/yuque/recheck  单篇重搜（id 或名字）
- POST /api/yuque/import   确认的文档（带 aid）→ 后台逐篇 ingest_yuque
"""
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import settings
from ..db import mysql
from ..ingest import arxiv_dl, yuque_lakebook, pipeline
from . import _tasks

router = APIRouter(prefix="/api/yuque", tags=["yuque"])

# 复用 pipeline._is_complete 判已完整入库
from ..ingest.pipeline import _is_complete  # noqa: E402


def _imported(slug: str) -> bool:
    """slug 是否已完整入库（filename=slug 在 arxiv_papers 且 _is_complete）。"""
    p = mysql.get_paper_by_filename(slug)
    return bool(p) and _is_complete(p["id"])


# ---- 请求模型 ----
class PrecheckReq(BaseModel):
    docs: List[Dict[str, str]]           # [{file, slug}]


class RecheckReq(BaseModel):
    query: str
    is_id: bool = False


class ImportReq(BaseModel):
    docs: List[Dict[str, Any]]            # [{file, slug, aid?}]


# ---- scan：含 imported 标记 ----
@router.post("/scan")
def scan() -> Dict[str, Any]:
    """列 yueque/ 下 .lakebook，docs 带 imported 标记。"""
    books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
    for b in books:
        for d in b["docs"]:
            d["imported"] = _imported(d["slug"])
    return {"books": books, "count": len(books)}


# ---- precheck：arxiv 搜 + 标题校验（不入库）----
def _arxiv_meta_by_title(title: str) -> Optional[Dict[str, Any]]:
    """search_top1(title) → to_metadata，搜不到 None。"""
    r = arxiv_dl.search_top1(title)
    if r is None:
        return None
    return arxiv_dl.to_metadata(r)


@router.post("/precheck")
def precheck(req: PrecheckReq) -> Dict[str, Any]:
    """对勾选文档 arxiv 搜 + 标题校验，返回 [{slug,yuque_title,arxiv_title,aid,abstract,matched}]。"""
    if not req.docs:
        raise HTTPException(status_code=400, detail="未选择文档")
    all_books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
    title_map = {}
    for b in all_books:
        for dd in b["docs"]:
            title_map[(b["file"], dd["slug"])] = dd["title"]

    items = []
    for i, d in enumerate(req.docs):
        file, slug = d.get("file"), d.get("slug")
        yuque_title = title_map.get((file, slug), "")
        try:
            meta = _arxiv_meta_by_title(yuque_title)
        except Exception:
            meta = None
        if meta is None:
            items.append({"slug": slug, "yuque_title": yuque_title,
                          "arxiv_title": "", "aid": "", "abstract": "", "matched": False})
        else:
            matched = arxiv_dl.title_match(yuque_title, meta.get("title", ""))
            items.append({"slug": slug, "yuque_title": yuque_title,
                          "arxiv_title": meta.get("title", ""), "aid": meta.get("aid", ""),
                          "abstract": (meta.get("abstract", "") or "")[:80], "matched": matched})
        if i < len(req.docs) - 1:
            time.sleep(settings.arxiv_search_interval)
    return {"items": items}


# ---- recheck：单篇重搜（id 或名字）----
@router.post("/recheck")
def recheck(req: RecheckReq) -> Dict[str, Any]:
    """id → search_by_id；名字 → search_top1。返回 {arxiv_title,aid,abstract}，搜到空。"""
    try:
        if req.is_id:
            r = arxiv_dl.search_by_id(req.query)
        else:
            r = arxiv_dl.search_top1(req.query)
    except Exception:
        r = None
    if r is None:
        return {"arxiv_title": "", "aid": "", "abstract": ""}
    meta = arxiv_dl.to_metadata(r)
    return {"arxiv_title": meta.get("title", ""), "aid": meta.get("aid", ""),
            "abstract": (meta.get("abstract", "") or "")[:80]}


# ---- import：确认的文档（带 aid）后台导入 ----
def _run_import(task_id: str, docs: List[Dict[str, Any]]):
    """后台线程：逐篇 read_doc_md + ingest_yuque(aid=...) + arxiv 间隔。"""
    from ..agent.tracing import get_tracer
    results = []
    pids = []
    all_books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
    title_map = {}
    for b in all_books:
        for dd in b["docs"]:
            title_map[(b["file"], dd["slug"])] = dd["title"]

    for i, d in enumerate(docs):
        file, slug = d.get("file"), d.get("slug")
        aid = d.get("aid")
        title = title_map.get((file, slug), "")

        def on_stage(stage: str, msg: str = "", _t=title):
            _tasks.update_task(task_id, stage=stage, msg=f"{_t[:30]}: {msg}")
        tracer = get_tracer("ingest_yuque", metadata={"slug": slug, "title": title, "aid": aid or ""})
        try:
            md = yuque_lakebook.read_doc_md(settings.yuque_dir / file, slug)
            info = pipeline.ingest_yuque(title, md, slug, on_stage=on_stage, tracer=tracer, aid=aid)
            results.append({"slug": slug, "title": title, **info})
            if info.get("paper_id"):
                pids.append(info["paper_id"])
        except Exception as e:
            results.append({"slug": slug, "title": title, "error": str(e)})
        finally:
            tracer.flush()
        if i < len(docs) - 1:
            time.sleep(settings.arxiv_search_interval)
    _tasks.update_task(task_id, status="done", stage="done",
                       msg=f"完成 {len(results)} 篇（入库 {len(pids)}）",
                       paper_ids=pids, results=results)


@router.post("/import")
def import_docs(req: ImportReq) -> Dict[str, Any]:
    if not req.docs:
        raise HTTPException(status_code=400, detail="未选择文档")
    task_id = _tasks.create_task("yuque_import", label=f"{len(req.docs)} 篇语雀笔记")
    _tasks.start_thread(_run_import, args=(task_id, req.docs))
    return {"task_id": task_id, "count": len(req.docs)}
```

- [ ] **Step 4: 运行确认通过**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_api.py -v`
Expected: 8 PASS

- [ ] **Step 5: 回归（api 改动不破坏）**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_api.py test_yuque_ingest.py test_arxiv_title_match.py -v`
Expected: 全 PASS

- [ ] **Step 6: Commit**

```bash
git add backend/api/yuque.py backend/tests/test_yuque_api.py
git commit -m "feat(yuque-v2): precheck/recheck 接口 + scan imported 标记 + import 用 aid

- precheck：arxiv 搜+title_match 校验返回匹配对比（不入库）
- recheck：单篇 id/名字重搜
- scan：docs 带 imported 标记（_is_complete 判定）
- import：docs 带 aid，ingest_yuque 用 search_by_id 精确取
- 8 passed

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 4: 前端（页面加载即展示 + 预检弹窗 + 确认导入弹窗）

**Files:**
- Modify: `frontend/src/api/yuque.ts`
- Modify: `frontend/src/views/YuqueView.vue`

**Interfaces:**
- Consumes: `POST /api/yuque/scan`（docs 含 imported）、`/precheck`、`/recheck`、`/import`、`trackTask`、`useTasks`（轮询 task 状态）。

- [ ] **Step 1: 改 `frontend/src/api/yuque.ts`**

```typescript
// 语雀 Lakebook 导入 API（v2：预检匹配 + 人工确认）
import { postJson } from './client'

export interface YuqueDoc { title: string; slug: string; imported?: boolean }
export interface YuqueBook { file: string; doc_count: number; docs: YuqueDoc[]; error?: string }

export interface PrecheckItem {
  slug: string; yuque_title: string; arxiv_title: string
  aid: string; abstract: string; matched: boolean
}

export const scanYuque = () =>
  postJson<{ books: YuqueBook[]; count: number }>('/api/yuque/scan', {})

export const precheckYuque = (docs: { file: string; slug: string }[]) =>
  postJson<{ items: PrecheckItem[] }>('/api/yuque/precheck', { docs })

export const recheckYuque = (query: string, is_id: boolean) =>
  postJson<{ arxiv_title: string; aid: string; abstract: string }>('/api/yuque/recheck', { query, is_id })

export const importYuque = (docs: { file: string; slug: string; aid?: string }[]) =>
  postJson<{ task_id: string; count: number }>('/api/yuque/import', { docs })
```

- [ ] **Step 2: 改 `frontend/src/views/YuqueView.vue` 全文**

```vue
<template>
  <div style="max-width:900px;margin:20px auto">
    <h2>语雀导入</h2>
    <div v-if="scanLoading" style="color:#888">加载语雀导出…</div>
    <el-collapse v-else v-model="activeBook" style="margin-top:12px">
      <el-collapse-item v-for="b in books" :key="b.file" :name="b.file">
        <template #title><b>{{ b.file }}</b>（{{ b.doc_count }} 篇）</template>
        <el-checkbox-group v-model="selected">
          <div v-for="d in b.docs" :key="d.slug" style="margin:4px 0">
            <el-checkbox :label="`${b.file}|${d.slug}`" :disabled="d.imported">
              {{ d.title }}
              <el-tag v-if="d.imported" size="small" type="info" style="margin-left:8px">已导入</el-tag>
            </el-checkbox>
          </div>
        </el-checkbox-group>
      </el-collapse-item>
    </el-collapse>
    <el-button type="primary" style="margin-top:16px" :disabled="!selected.length" :loading="prechecking"
               @click="doPrecheck">预检匹配（{{ selected.length }}）</el-button>

    <!-- 预检 + 确认弹窗 -->
    <el-dialog v-model="checkDlg" title="匹配确认" width="780px" :close-on-click-modal="false">
      <div v-if="prechecking" style="text-align:center;color:#888;padding:20px">arxiv 检索中…</div>
      <div v-else>
        <div v-for="(it, idx) in checkItems" :key="it.slug" style="margin:12px 0;border:1px solid #eee;padding:10px">
          <div>
            <el-tag :type="it.matched ? 'success' : 'danger'" size="small">{{ it.matched ? '✓匹配' : '⚠不符' }}</el-tag>
            <span style="margin-left:8px">语雀：{{ it.yuque_title }}</span>
          </div>
          <div style="margin-top:6px;color:#666">arxiv 命中：{{ it.arxiv_title || '（未找到）' }} <span v-if="it.aid">[{{ it.aid }}]</span></div>
          <!-- 不符时纠错 -->
          <div v-if="!it.matched" style="margin-top:8px">
            <el-input v-model="it._query" placeholder="输入 arxiv id 或论文标题重搜" style="width:360px" />
            <el-button size="small" :loading="it._reloading" @click="recheckOne(idx, false)">按名字重搜</el-button>
            <el-button size="small" :loading="it._reloading" @click="recheckOne(idx, true)">按 id 重搜</el-button>
          </div>
          <div style="margin-top:8px">
            <el-checkbox v-model="it._import">导入此篇</el-checkbox>
            <span v-if="it._import && it.aid" style="margin-left:8px;color:#67c23a">将用 aid={{ it.aid }} 精确入库</span>
          </div>
        </div>
      </div>
      <template #footer>
        <el-button @click="checkDlg = false">取消</el-button>
        <el-button type="success" :disabled="!importableCount" :loading="importing"
                   @click="doImport">确认导入（{{ importableCount }}）</el-button>
      </template>
    </el-dialog>

    <!-- 导入进度 -->
    <el-dialog v-model="progDlg" title="导入进度" width="560px" :close-on-click-modal="false" :show-close="false">
      <div v-if="taskStatus">
        <el-steps :active="stageIdx(taskStatus.stage)" finish-status="success">
          <el-step title="arxiv搜" /><el-step title="分块" /><el-step title="向量化" />
          <el-step title="报告" /><el-step title="图谱" />
        </el-steps>
        <div style="margin-top:12px;color:#666">{{ taskStatus.msg }}</div>
        <div v-if="taskStatus.status === 'done'" style="margin-top:8px;color:#67c23a">
          完成：{{ doneCount }} 篇入库</div>
      </div>
      <template #footer>
        <el-button v-if="taskStatus && taskStatus.status === 'done'" type="primary" @click="finishImport">完成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import { scanYuque, precheckYuque, recheckYuque, importYuque, type YuqueBook, type PrecheckItem } from '../api/yuque'
import { trackTask, useTasks } from '../stores/tasks'
import { pollTask, type TaskStatus } from '../api/papers'

const books = ref<YuqueBook[]>([])
const activeBook = ref<string[]>([])
const selected = ref<string[]>([])
const scanLoading = ref(true)

const checkDlg = ref(false)
const prechecking = ref(false)
interface CheckRow extends PrecheckItem { _query: string; _reloading: boolean; _import: boolean }
const checkItems = ref<CheckRow[]>([])

const progDlg = ref(false)
const importing = ref(false)
const taskStatus = ref<TaskStatus | null>(null)
let pollTimer: ReturnType<typeof setInterval> | null = null

const importableCount = computed(() => checkItems.value.filter(it => it._import && it.aid).length)
const doneCount = computed(() => taskStatus.value?.paper_ids?.length ?? 0)

const STAGES = ['arxiv_search', 'chunking', 'embedding', 'reporting', 'graphing', 'extracting']
function stageIdx(s: string) { return Math.max(0, STAGES.indexOf(s)) }

async function loadScan() {
  scanLoading.value = true
  try {
    const r = await scanYuque()
    books.value = r.books
    if (books.value.length) activeBook.value = [books.value[0].file]
  } catch (e: any) { ElMessage.error('加载失败：' + (e.message || e)) }
  finally { scanLoading.value = false }
}
onMounted(loadScan)

async function doPrecheck() {
  prechecking.value = true
  checkDlg.value = true
  const docs = selected.value.map(k => { const [file, slug] = k.split('|'); return { file, slug } })
  try {
    const r = await precheckYuque(docs)
    checkItems.value = r.items.map(it => ({ ...it, _query: '', _reloading: false, _import: it.matched }))
  } catch (e: any) { ElMessage.error('预检失败：' + (e.message || e)) }
  finally { prechecking.value = false }
}

async function recheckOne(idx: number, is_id: boolean) {
  const it = checkItems.value[idx]
  if (!it._query.trim()) { ElMessage.warning('请输入 arxiv id 或标题'); return }
  it._reloading = true
  try {
    const r = await recheckYuque(it._query.trim(), is_id)
    it.arxiv_title = r.arxiv_title; it.aid = r.aid; it.abstract = r.abstract
    it.matched = r.arxiv_title ? matchTitle(it.yuque_title, r.arxiv_title) : false
    if (!r.arxiv_title) ElMessage.warning('未搜到，请换 id/标题')
  } catch (e: any) { ElMessage.error('重搜失败：' + (e.message || e)) }
  finally { it._reloading = false }
}
// 前端简单匹配判定（与后端 title_match 一致逻辑，仅用于显示）
function matchTitle(a: string, b: string): boolean {
  const ta = new Set((a.match(/[A-Za-z]+/g) || []).filter(w => w.length >= 2).map(w => w.toLowerCase()))
  const tb = new Set((b.match(/[A-Za-z]+/g) || []).filter(w => w.length >= 2).map(w => w.toLowerCase()))
  if (!ta.size || !tb.size) return false
  return (ta.size && tb.size && [...ta].filter(x => tb.has(x)).length / new Set([...ta, ...tb]).size) >= 0.6
}

async function doImport() {
  importing.value = true
  const docs = checkItems.value.filter(it => it._import && it.aid).map(it => {
    const file = selected.value.find(k => k.endsWith('|' + it.slug))?.split('|')[0] || ''
    return { file, slug: it.slug, aid: it.aid }
  })
  try {
    const r = await importYuque(docs)
    trackTask(r.task_id, 'yuque_import', `${r.count} 篇`)
    checkDlg.value = false
    progDlg.value = true
    pollTask(r.task_id).then(t => { taskStatus.value = t })  // 初始
    pollTimer = setInterval(async () => {
      const t = await pollTask(r.task_id)
      taskStatus.value = t
      if (t.status === 'done' || t.status === 'failed') {
        if (pollTimer) { clearInterval(pollTimer); pollTimer = null }
        if (t.status === 'done') { await loadScan(); selected.value = [] }
      }
    }, 2000)
  } catch (e: any) { ElMessage.error('导入失败：' + (e.message || e)); importing.value = false }
}

function finishImport() {
  progDlg.value = false; importing.value = false; taskStatus.value = null
}
onUnmounted(() => { if (pollTimer) clearInterval(pollTimer) })
</script>
```

- [ ] **Step 3: build 验证**

Run: `cd frontend && npm run build`
Expected: build PASS（vue-tsc 通过）

- [ ] **Step 4: Commit**

```bash
git add frontend/src/api/yuque.ts frontend/src/views/YuqueView.vue
git commit -m "feat(yuque-v2): 前端页面加载即按 lakebook 展示 + 预检弹窗 + 确认导入弹窗

- 去掉扫描按钮，onMounted 即 scan，el-collapse 按 lakebook 展示
- 已导入 doc checkbox 禁用 + 标签
- 预检弹窗：匹配/不符对比，不符可输 id/名字重搜
- 确认导入弹窗：el-steps 进度，完成刷新 scan

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 5: 端到端验证 + push

**Files:** 无（验证 + push）

- [ ] **Step 1: 全部非 e2e 测试**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_arxiv_title_match.py test_yuque_api.py test_yuque_ingest.py test_yuque_parser.py test_yuque_lakebook.py test_graph_b3_pure.py test_tracing.py -v`
Expected: 全 PASS

- [ ] **Step 2: 启动前后端，手动 e2e**

```
后端: cd paper_agent && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8001
前端: cd frontend && npm run dev
```
浏览器 http://localhost:5173 → 「语雀导入」→ 页面自动列 lakebook → 展开 → 勾选未导入的 → 预检匹配 → 弹窗看匹配/不符 → 不符的输 arxiv id 重搜 → 确认导入 → 弹窗看进度 → 完成刷新。
Expected: 已导入的禁用；OV-DETR 预检显示⚠不符，重搜正确 id 后✓；导入后该篇变"已导入"。
（依赖 docker langfuse/MySQL/Qdrant。）

- [ ] **Step 3: push develop-yuque-import（Clash 代理需开）**

```bash
git push origin develop-yuque-import
```

---

## Self-Review

- §2.1 预检匹配 → Task 3 precheck + Task 4 弹窗 ✅
- §2.2 人工确认/纠错 → Task 4 recheckOne + 弹窗 ✅
- §2.3 决策1 标题相似度 → Task 1 title_match ✅
- §2.3 决策2 不符手动纠错 → Task 3 recheck + Task 4 输入框 ✅
- §2.3 决策3 导入用 aid 精确搜 → Task 2 ingest_yuque aid + Task 3 import ✅
- §2.3 决策4 预检/重搜不 trace → Task 3 precheck/recheck 同步不入库 ✅
- §3.1 arxiv_dl 工具 → Task 1 ✅
- §3.2 precheck/recheck/scan-imported/import-aid → Task 3 ✅
- §3.3 ingest_yuque aid → Task 2 ✅
- §3.4 前端去扫描按钮/折叠/已导入禁用/弹窗 → Task 4 ✅
- §5 测试 → Task 1/2/3 ✅
- §6 风险（search_by_id AssertionError）→ Global Constraints + Task 2/3 try/except ✅

无 placeholder；类型一致（`ingest_yuque(...,aid=None)`、`precheck(req)->{items}`、`recheck(req)->{arxiv_title,aid,abstract}`、scan docs 含 `imported` 全程一致）。
