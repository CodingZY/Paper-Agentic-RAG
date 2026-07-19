# 语雀论文阅读记录导入 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 从本地语雀 `.lakebook` 导出批量导入论文阅读记录到 paper_agent，作为"论文"入库（arxiv 元数据 + 语雀 md 正文），进图谱、可检索。

**Architecture:** 新管线 `ingest_yuque`：Lake HTML→md（`yuque_parser.py`，纯加粗独占段→`#`标题）→ arxiv 搜元数据（不下载PDF/不MinerU）→ arxiv_papers → md 切块入 paper_chunks → 向量化 → LLM 读语雀 md 生成七字段报告（arxiv abstract 补缺）→ graph_node 连边。复用现有 parser/chunker/embed/metadata/graph 全链，去掉 PDF/MinerU。

**Tech Stack:** Python 3.10（conda `agent_env`，`D:/Anaconda3/envs/agent_env/python.exe`）、BeautifulSoup4（已装 4.15.0）、FastAPI、Vue3+Vite、pytest。

**分支：** `develop-yuque-import`（基于 v2.1 `b1f354b`）。所有 commit 在此分支。

## Global Constraints

- 测试命令前缀：`cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest <file> -v`（conftest 已把 paper_agent 加入 sys.path + autouse 锁 TRACER_BACKEND=inprocess）。
- `.env` 已在 `.gitignore`，绝 commit；`yueque/`（lakebook 笔记数据）已加入 `.gitignore`，绝 commit。
- 节点/管线函数现有模式不改动；新管线只新增文件 + pipeline.py 加一个函数。
- commit 末尾加 `Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>`。
- Lake HTML body 在 `<slug>.json` 的 `doc` dict 的 `body` 字段（`doc.body`），`$meta.json` 的 `meta` 字段是 JSON string，parse 后含 `docs[]`（每文档 `title`+`slug`）。
- 标题识别规则：纯结构 —— `<p class="ne-p">` 段落里所有文本节点都在 `<strong>` 内（整段只有加粗文本）→ `#` 标题。不靠关键词。

---

## File Structure

- **Create** `backend/ingest/yuque_parser.py` — Lake HTML → 带 `#` 标题的 md（BeautifulSoup）。
- **Create** `backend/ingest/yuque_lakebook.py` — `.lakebook` tar 读取：列 docs（meta）+ 取单文档 md。
- **Create** `backend/tests/test_yuque_parser.py` — Lake HTML 解析纯函数测试。
- **Create** `backend/tests/test_yuque_lakebook.py` — tar 读取纯函数测试。
- **Modify** `backend/ingest/pipeline.py` — 加 `ingest_yuque(title, md_text, slug, on_stage, tracer)`。
- **Create** `backend/tests/test_yuque_ingest.py` — ingest_yuque 流程测试（mock arxiv/LLM）。
- **Modify** `backend/config.py` — Settings 加 `yuque_dir`/`arxiv_search_interval`。
- **Modify** `.env` — 加 `YUQUE_DIR=yueque` + `ARXIV_SEARCH_INTERVAL=3`。
- **Create** `backend/api/yuque.py` — `/api/yuque/scan` + `/api/yuque/import`。
- **Modify** `backend/main.py` — include yuque router。
- **Create** `frontend/src/api/yuque.ts` — scan/import API。
- **Create** `frontend/src/views/YuqueView.vue` — 扫描/勾选/导入页。
- **Modify** `frontend/src/router/index.ts` + `App.vue` — 加路由 + 导航。

---

## Task 1: Lake HTML → md 解析器

**Files:**
- Create: `backend/ingest/yuque_parser.py`
- Test: `backend/tests/test_yuque_parser.py`

**Interfaces:**
- Produces: `html_to_md(body_html: str) -> str`（Lake HTML → 带 `#` 标题的 md 字符串）。

- [ ] **Step 1: 写失败测试 `test_yuque_parser.py`**

```python
# -*- coding: utf-8 -*-
"""yuque_parser：Lake HTML → md 纯函数测试（不依赖外部）。"""
from backend.ingest.yuque_parser import html_to_md


def _wrap(inner):
    return f'<div class="lake-content">{inner}</div>'


def test_bold_only_paragraph_becomes_heading():
    # 整段只有加粗文本 → # 标题
    html = _wrap('<p class="ne-p"><strong><span class="ne-text">思想方法</span></strong></p>'
                 '<p class="ne-p"><span class="ne-text">正文内容</span></p>')
    md = html_to_md(html)
    assert "# 思想方法" in md
    assert "正文内容" in md


def test_bold_with_non_bold_text_not_heading():
    # 段落含非加粗文本 → 不是标题（普通段落）
    html = _wrap('<p class="ne-p"><strong>加粗</strong><span class="ne-text">和普通</span></p>')
    md = html_to_md(html)
    assert "# 加粗和普通" not in md
    assert "加粗和普通" in md


def test_image_to_md():
    html = _wrap('<p class="ne-p"><img src="https://cdn.nlark.com/x.png" alt="图1"></p>')
    md = html_to_md(html)
    assert "![图1](https://cdn.nlark.com/x.png)" in md


def test_list_to_md():
    html = _wrap('<ul class="ne-ul"><li>条目1</li><li>条目2</li></ul>'
                 '<ol class="ne-ol"><li>一</li><li>二</li></ol>')
    md = html_to_md(html)
    assert "- 条目1" in md and "- 条目2" in md
    assert "1. 一" in md and "2. 二" in md


def test_link_in_paragraph():
    html = _wrap('<p class="ne-p"><a href="https://github.com/x"><span class="ne-text">代码</span></a></p>')
    md = html_to_md(html)
    assert "[代码](https://github.com/x)" in md


def test_empty_body_returns_empty():
    assert html_to_md("") == ""
    assert html_to_md("<div class='lake-content'></div>") == ""


def test_no_lake_content_uses_root():
    # 无 lake-content 包裹 → 用 soup 根兜底
    html = '<p class="ne-p"><strong>标题</strong></p>'
    md = html_to_md(html)
    assert "# 标题" in md
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_parser.py -v`
Expected: FAIL（`ModuleNotFoundError: backend.ingest.yuque_parser`）

- [ ] **Step 3: 创建 `backend/ingest/yuque_parser.py`**

```python
# -*- coding: utf-8 -*-
"""yuque_parser.py：语雀 Lake HTML → 带 # 标题的 markdown。

语雀 Lake 富文本：板块标题不是 <h> 标签，而是 <p class="ne-p"><strong><span>...</span></strong></p>
（整段只有加粗文本的段落）。纯结构规则识别为 # 标题（不靠关键词），尊重笔记实际写法。
下游复用 parser._md_txt_to_blocks 按 # 切 section。
"""
from typing import List
from bs4 import BeautifulSoup, NavigableString, Tag


def _all_text_in_strong(p: Tag) -> bool:
    """段落里所有非空文本节点是否都在 <strong> 内（=整段只有加粗文本）。"""
    found_strong_text = False
    for node in p.descendants:
        if not (isinstance(node, NavigableString) and str(node).strip()):
            continue
        # 向上找祖先是否在 <strong>（且 <strong> 在本 p 内）
        parent = node.parent
        in_strong = False
        while parent is not None and parent is not p:
            if parent.name == "strong":
                in_strong = True
                break
            parent = parent.parent
        if not in_strong:
            return False
        found_strong_text = True
    return found_strong_text


def _paragraph_to_md(p: Tag) -> str:
    """单个 ne-p 段落 → md：纯加粗独占 → # 标题；含图 → ![]()；否则纯文本（保留链接/加粗）。"""
    if _all_text_in_strong(p):
        text = p.get_text(strip=True)
        if text:
            return f"\n# {text}\n"
    imgs = p.find_all("img")
    if imgs:
        out = []
        for img in imgs:
            src = img.get("src") or img.get("data-src") or ""
            alt = img.get("alt") or ""
            out.append(f"![{alt}]({src})")
        return "\n\n".join(out)
    # 普通段落：手工保留链接 + 加粗
    return _inline_to_md(p)


def _inline_to_md(el: Tag) -> str:
    """把内联节点转 md（保留 [text](href) 和 **bold**）。"""
    parts: List[str] = []
    for node in el.children:
        if isinstance(node, NavigableString):
            parts.append(str(node))
        elif isinstance(node, Tag):
            if node.name == "a":
                href = node.get("href") or ""
                txt = node.get_text(strip=True)
                parts.append(f"[{txt}]({href})")
            elif node.name == "strong" or node.name == "b":
                parts.append(f"**{node.get_text(strip=True)}**")
            elif node.name == "br":
                parts.append("\n")
            elif node.name == "img":
                src = node.get("src") or ""
                alt = node.get("alt") or ""
                parts.append(f"![{alt}]({src})")
            elif node.name == "span":
                parts.append(_inline_to_md(node))
            else:
                parts.append(node.get_text(strip=True))
    return "".join(parts).strip()


def _list_to_md(el: Tag) -> str:
    lines: List[str] = []
    items = el.find_all("li", recursive=False)
    for i, li in enumerate(items):
        txt = li.get_text(strip=True)
        prefix = "- " if el.name == "ul" else f"{i + 1}. "
        lines.append(f"{prefix}{txt}")
    return "\n".join(lines)


def _table_to_md(el: Tag) -> str:
    rows = el.find_all("tr")
    if not rows:
        return ""
    md: List[str] = []
    for ri, tr in enumerate(rows):
        cells = [c.get_text(strip=True) for c in tr.find_all(["td", "th"])]
        md.append("| " + " | ".join(cells) + " |")
        if ri == 0:
            md.append("| " + " | ".join(["---"] * len(cells)) + " |")
    return "\n".join(md)


def html_to_md(body_html: str) -> str:
    """Lake HTML → 带 # 标题的 md 字符串。空输入返回空。"""
    if not body_html or not body_html.strip():
        return ""
    soup = BeautifulSoup(body_html, "html.parser")
    root = soup.find("div", class_="lake-content") or soup
    md_lines: List[str] = []
    for el in root.children:
        if isinstance(el, NavigableString):
            s = str(el).strip()
            if s:
                md_lines.append(s)
            continue
        if not isinstance(el, Tag):
            continue
        name = el.name
        cls = el.get("class") or []
        if name == "p" and "ne-p" in cls:
            txt = _paragraph_to_md(el)
            if txt:
                md_lines.append(txt)
        elif name in ("ul", "ol"):
            lst = _list_to_md(el)
            if lst:
                md_lines.append(lst)
        elif name == "blockquote":
            t = el.get_text(strip=True)
            if t:
                md_lines.append("> " + t.replace("\n", "\n> "))
        elif name == "table":
            tbl = _table_to_md(el)
            if tbl:
                md_lines.append(tbl)
        elif name == "p":
            # ne-p 外的普通 p（兜底）
            t = el.get_text(strip=True)
            if t:
                md_lines.append(t)
        else:
            t = el.get_text(strip=True)
            if t:
                md_lines.append(t)
    return "\n\n".join(md_lines)
```

- [ ] **Step 4: 运行确认通过**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_parser.py -v`
Expected: 7 PASS

- [ ] **Step 5: Commit**

```bash
git add backend/ingest/yuque_parser.py backend/tests/test_yuque_parser.py
git commit -m "feat(yuque): Lake HTML → md 解析器（纯加粗独占段→# 标题）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 2: .lakebook tar 读取

**Files:**
- Create: `backend/ingest/yuque_lakebook.py`
- Test: `backend/tests/test_yuque_lakebook.py`

**Interfaces:**
- Consumes: `yuque_parser.html_to_md`。
- Produces: `list_lakebooks(dir_path) -> List[Dict]`、`read_meta(path) -> List[Dict]`（`[{title,slug}]`）、`read_doc_md(path, slug) -> str`。

- [ ] **Step 1: 写失败测试 `test_yuque_lakebook.py`**

```python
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
        tf.addfile(tarfile.TarInfo(f"{BOOK_ID}/$meta.json"), io.BytesIO(meta_bytes))
        doc_bytes = json.dumps(doc).encode("utf-8")
        tf.addfile(tarfile.TarInfo(f"{BOOK_ID}/{SLUG}.json"), io.BytesIO(doc_bytes))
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
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_lakebook.py -v`
Expected: FAIL（`ModuleNotFoundError: backend.ingest.yuque_lakebook`）

- [ ] **Step 3: 创建 `backend/ingest/yuque_lakebook.py`**

```python
# -*- coding: utf-8 -*-
"""yuque_lakebook.py：.lakebook（语雀 Lakebook 导出，tar 包）读取。

结构（已验）：tar 内 <book_id>/$meta.json + <book_id>/<slug>.json。
$meta.json 的 meta 字段是 JSON string，parse 后含 docs[]（每文档 title + slug）。
文档 <slug>.json 的 doc dict 的 body 字段是 Lake HTML。
内存解压，不落盘。
"""
import io
import json
import tarfile
from pathlib import Path
from typing import Any, Dict, List, Optional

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
```

- [ ] **Step 4: 运行确认通过**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_lakebook.py -v`
Expected: 4 PASS

- [ ] **Step 5: Commit**

```bash
git add backend/ingest/yuque_lakebook.py backend/tests/test_yuque_lakebook.py
git commit -m "feat(yuque): .lakebook tar 读取（read_meta/read_doc_md/list_lakebooks）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 3: 配置 + 真实 lakebook 烟测

**Files:**
- Modify: `backend/config.py`
- Modify: `.env`

**Interfaces:**
- Produces: `settings.yuque_dir: Path`、`settings.arxiv_search_interval: int`。

- [ ] **Step 1: 改 `.env`，在末尾追加**

```
# 语雀 Lakebook 导入
YUQUE_DIR=yueque
ARXIV_SEARCH_INTERVAL=3
```

- [ ] **Step 2: 改 `backend/config.py` Settings + get_settings()**

Settings dataclass 的 `# --- Tracing (langfuse) ---` 块**之后**加：
```python
    # --- 语雀 Lakebook 导入 ---
    yuque_dir: Path
    arxiv_search_interval: int
```

get_settings() 返回的 `langfuse_secret_key=...` 之后加：
```python
        yuque_dir=root / os.getenv("YUQUE_DIR", "yueque"),
        arxiv_search_interval=_int(os.getenv("ARXIV_SEARCH_INTERVAL"), 3),
```

- [ ] **Step 3: 验证配置 + 真实 lakebook 烟测**

Run:
```
cd backend && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -c "
import sys; sys.path.insert(0,'..')
from backend.config import settings
print('yuque_dir:', settings.yuque_dir, 'exists:', settings.yuque_dir.exists())
from backend.ingest import yuque_lakebook
books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
print('lakebooks:', [(b['file'], b['doc_count']) for b in books])
# 取第一篇真实文档转 md 烋测
if books and books[0]['docs']:
    slug = books[0]['docs'][0]['slug']
    title = books[0]['docs'][0]['title']
    md = yuque_lakebook.read_doc_md(settings.yuque_dir / books[0]['file'], slug)
    print('doc:', title, 'md_len:', len(md))
    print('md 前200:', md[:200])
"
```
Expected: 打印 yuque_dir 存在、lakebooks 含 `('论文.lakebook', 104)`、第一篇 md 非空且含 `#` 标题。

- [ ] **Step 4: Commit**

```bash
git add backend/config.py
git commit -m "feat(yuque): 配置 YUQUE_DIR/ARXIV_SEARCH_INTERVAL

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 4: ingest_yuque 管线

**Files:**
- Modify: `backend/ingest/pipeline.py`（加 `ingest_yuque`）
- Test: `backend/tests/test_yuque_ingest.py`

**Interfaces:**
- Consumes: `arxiv_dl.search_top1(query)->arxiv.Result`、`arxiv_dl.to_metadata(result)->{aid,filename,title,abstract,authors,date,pdf_url}`、`parser._md_txt_to_blocks`+`_sections_from_blocks`、`chunker.chunk_and_store(df,paper_id)->int`、`embed.embed_chunks`/`embed_abstract`/`build_chunk_metadata`、`metadata.generate_report/store_report`、`metadata.extract_keywords_entities/store_graph_node`、`graph.build_edges`。
- Produces: `ingest_yuque(title, md_text, slug, on_stage=None, tracer=None) -> Dict[str, Any]`。

- [ ] **Step 1: 写失败测试 `test_yuque_ingest.py`**

```python
# -*- coding: utf-8 -*-
"""ingest_yuque 流程测试（mock arxiv + LLM，不连真实服务）。"""
import sys
from pathlib import Path

import pytest
from unittest.mock import MagicMock

from backend.ingest import pipeline, arxiv_dl
from backend.db import mysql


MD_TEXT = "# 思想方法\n\n核心方法是对比学习。\n\n# 实验\n\n在 COCO 上取得 40 mAP。"
TITLE = "Test Paper: A Method"
SLUG = "testslug"


def test_ingest_yuque_search_not_found(monkeypatch, tmp_path):
    """arxiv 搜不到 → skipped，不入库。"""
    monkeypatch.setattr(arxiv_dl, "search_top1", lambda q, max_results=1: None)
    r = pipeline.ingest_yuque(TITLE, MD_TEXT, SLUG)
    assert r["skipped"] is True
    assert "arxiv" in r.get("reason", "").lower() or "未找到" in r.get("reason", "")
    assert mysql.get_paper_by_filename(SLUG) is None


def test_ingest_yuque_full_flow(monkeypatch, tmp_path):
    """搜到 → 全流程入库（arxiv_papers + chunks + report + node + 向量）。mock LLM + embed。"""
    # mock arxiv search_top1 返回一个 fake Result，to_metadata 走真函数（用 fake result）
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
            try: qdrant.delete_chunk_points([c["qdrant_point_id"] for c in mysql.get_chunks(r["paper_id"]) if c.get("qdrant_point_id")])
            except Exception: pass
            try: qdrant.delete_abstract_point(r["paper_id"])
            except Exception: pass
            mysql.delete_paper(r["paper_id"])
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_ingest.py -v`
Expected: FAIL（`AttributeError: module 'backend.ingest.pipeline' has no attribute 'ingest_yuque'`）

- [ ] **Step 3: 在 `backend/ingest/pipeline.py` 末尾加 `ingest_yuque`**

```python
def ingest_yuque(title: str, md_text: str, slug: str,
                 on_stage: Optional[Callable[[str, str], None]] = None,
                 tracer=None) -> Dict[str, Any]:
    """语雀笔记 → 论文入库：arxiv 搜元数据（不下载PDF/不MinerU）+ 语雀md当正文。

    :param title: 论文题（= 语雀文档标题）。
    :param md_text: 语雀 Lake HTML 转出的 md（yuque_parser.html_to_md）。
    :param slug: 语雀文档 slug，作为 filename（幂等去重）。
    :return: {"paper_id","slug","skipped","chunks","reason?"}。skipped=True 表示 arxiv 未找到。
    """
    def _stage(stage: str, msg: str = ""):
        if on_stage:
            try: on_stage(stage, msg)
            except Exception: pass

    def _span(name: str):
        return tracer.span(name) if tracer is not None else None

    # ---- 幂等：slug 已完整入库 → 跳过 ----
    existing = mysql.get_paper_by_filename(slug)
    if existing and _is_complete(existing["id"]):
        logger.info("ingest_yuque 跳过(已完整入库): %s -> paper_id=%s", slug, existing["id"])
        _stage("done", "已完整入库，跳过")
        if tracer is not None:
            sp = tracer.span("skip"); sp.record(skipped=True, existing_paper_id=existing["id"]); sp.finish()
        return {"paper_id": existing["id"], "slug": slug, "skipped": True,
                "chunks": len(mysql.get_chunks(existing["id"])), "reason": "已完整入库"}

    # ---- arxiv 搜元数据 ----
    _stage("arxiv_search", f"arxiv 搜索: {title}")
    sp = _span("arxiv_search")
    try:
        result = arxiv_dl.search_top1(title)
    finally:
        if sp: sp.finish()
    if result is None:
        _stage("skipped", "arxiv 未找到该论文")
        if tracer is not None:
            sp = tracer.span("skip"); sp.record(skipped=True, reason="arxiv_not_found"); sp.finish()
        return {"paper_id": None, "slug": slug, "skipped": True, "reason": "arxiv 未找到"}
    meta = arxiv_dl.to_metadata(result)

    # ---- 入 arxiv_papers（filename=slug，pdf_url 真实但不下PDF）----
    _stage("analyzing", "入库论文元数据…")
    rec = mysql.insert_paper(filename=slug, title=meta["title"],
                             abstract=meta["abstract"], authors=meta["authors"],
                             date=meta["date"], pdf_url=meta["pdf_url"])
    paper_id = rec["id"]
    paper = mysql.get_paper(paper_id)

    # ---- 语雀 md 分块 → paper_chunks（直接处理 md 字符串，不落盘）----
    _stage("chunking", "笔记分块入库…")
    sp = _span("chunk")
    try:
        blocks = parser._md_txt_to_blocks(md_text)
        df = parser._sections_from_blocks(blocks)
        n = chunker.chunk_and_store(df, paper_id)
    finally:
        if sp: sp.finish()

    # ---- 向量化 chunk + abstract ----
    _stage("embedding", "向量化中…")
    sp = _span("embed")
    try:
        qdrant.ensure_collections()
        embed.embed_chunks(paper_id)
    finally:
        if sp: sp.finish()

    # ---- LLM 七字段报告（主体语雀 md + arxiv abstract 补缺）----
    _stage("reporting", "LLM 生成报告…")
    sp = _span("llm_report")
    try:
        report_input = f"论文阅读笔记：\n{md_text}\n\narxiv 摘要（补充信息）：\n{meta.get('abstract','')}"
        report_obj = metadata.generate_report(report_input)
    finally:
        if sp: sp.finish()
    if report_obj is None:
        logger.warning("ingest_yuque: 报告生成失败 %s，继续", slug)
    else:
        metadata.store_report(paper_id, report_obj)
    report = report_obj.model_dump() if report_obj else {}

    # ---- keywords/entities → graph_node（用 arxiv abstract）----
    _stage("extracting", "抽取关键词/实体…")
    sp = _span("llm_keywords")
    try:
        ke = metadata.extract_keywords_entities(meta["abstract"])
    finally:
        if sp: sp.finish()
    if ke is None:
        logger.warning("ingest_yuque: keywords/entities 失败 %s", slug)
        ke = metadata.KeywordsEntities(top_keywords=[], top_entities=[])
    metadata.store_graph_node(paper_id, ke, meta["abstract"])

    # ---- abstract 向量入 paper_abstracts ----
    chunk_meta = embed.build_chunk_metadata(paper, report, ke.keywords, ke.entities)
    embed.embed_abstract(paper_id, chunk_meta)

    # ---- 建图（新论文 + 已有 node）----
    _stage("graphing", "建立图谱连边…")
    sp = _span("graph")
    try:
        all_node_pids = [n["paper_id"] for n in mysql.list_graph_nodes()]
        build_graph(list(set(all_node_pids + [paper_id])))
    except Exception as e:
        logger.warning("ingest_yuque build_graph 失败(不阻断): %s", e)
    finally:
        if sp: sp.finish()

    _stage("done", f"入库完成，{n} chunks")
    logger.info("ingest_yuque 完成: %s -> paper_id=%s chunks=%s", slug, paper_id, n)
    return {"paper_id": paper_id, "slug": slug, "skipped": False, "chunks": n}
```

注：`pipeline.py` 顶部已 import `from . import parser, metadata, embed, chunker, graph` 和 `from . import arxiv_dl`、`from ..db import mysql, qdrant`（见现有文件），无需加 import。

- [ ] **Step 4: 运行确认通过**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_ingest.py -v`
Expected: 2 PASS（搜不到 skipped + 全流程入库）

- [ ] **Step 5: 回归确认（pipeline 改动不破坏现有）**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_graph_b3_pure.py test_tracing.py -v`
Expected: 全 PASS

- [ ] **Step 6: Commit**

```bash
git add backend/ingest/pipeline.py backend/tests/test_yuque_ingest.py
git commit -m "feat(yuque): ingest_yuque 管线（arxiv元数据+语雀md正文+报告，不下载PDF）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 5: 后端 API（scan + import）

**Files:**
- Create: `backend/api/yuque.py`
- Modify: `backend/main.py`（include router）

**Interfaces:**
- Consumes: `yuque_lakebook.list_lakebooks`、`yuque_lakebook.read_doc_md`、`pipeline.ingest_yuque`、`_tasks`、`get_tracer`。
- Produces: `POST /api/yuque/scan`、`POST /api/yuque/import`。

- [ ] **Step 1: 创建 `backend/api/yuque.py`**

```python
# -*- coding: utf-8 -*-
"""api/yuque.py：语雀 Lakebook 导入接口。

- POST /api/yuque/scan   扫 yueque/ 下 .lakebook，返回文档清单（只读 meta）
- POST /api/yuque/import  勾选的文档 → 后台逐篇 ingest_yuque（复用 _tasks 状态机）
"""
import time
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import settings
from ..ingest import yuque_lakebook, pipeline
from . import _tasks

router = APIRouter(prefix="/api/yuque", tags=["yuque"])


class ImportReq(BaseModel):
    docs: List[Dict[str, str]]   # [{file, slug}]


@router.post("/scan")
def scan() -> Dict[str, Any]:
    """扫 yueque/ 下所有 .lakebook，返回 [{file, doc_count, docs:[{title,slug}]}]。"""
    books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
    return {"books": books, "count": len(books)}


def _run_import(task_id: str, docs: List[Dict[str, str]]):
    """后台线程：逐篇 read_doc_md + ingest_yuque + arxiv 搜索间隔。"""
    from ..agent.tracing import get_tracer
    results = []
    pids = []
    for i, d in enumerate(docs):
        file, slug = d.get("file"), d.get("slug")
        # 取文档标题（从 meta）
        books = yuque_lakebook.list_lakebooks(settings.yuque_dir)
        title = ""
        for b in books:
            if b["file"] == file:
                title = next((dd["title"] for dd in b["docs"] if dd["slug"] == slug), "")
                break

        def on_stage(stage: str, msg: str = "", _t=title):
            _tasks.update_task(task_id, stage=stage, msg=f"{_t[:30]}: {msg}")
        tracer = get_tracer("ingest_yuque", metadata={"slug": slug, "title": title})
        try:
            md = yuque_lakebook.read_doc_md(settings.yuque_dir / file, slug)
            info = pipeline.ingest_yuque(title, md, slug, on_stage=on_stage, tracer=tracer)
            results.append({"slug": slug, "title": title, **info})
            if info.get("paper_id"):
                pids.append(info["paper_id"])
        except Exception as e:
            results.append({"slug": slug, "title": title, "error": str(e)})
        finally:
            tracer.flush()
        # arxiv 搜索间隔（防 429，非最后一篇）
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

- [ ] **Step 2: 在 `backend/main.py` include router**

在 `app.include_router(outputs_api.router)` 之后加：
```python
from .api import yuque as yuque_api
app.include_router(yuque_api.router)
```
（import 加在顶部 `from .api import outputs as outputs_api` 之后那组）

- [ ] **Step 3: import + 端点验证（不连真 arxiv，验 scan）**

Run:
```
cd backend && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -c "
import sys; sys.path.insert(0,'..')
from backend.main import app
from fastapi.testclient import TestClient
c = TestClient(app)
r = c.post('/api/yuque/scan')
print('scan status:', r.status_code)
j = r.json()
print('books:', [(b['file'], b['doc_count']) for b in j['books']])
"
```
Expected: `scan status: 200`，books 含 `('论文.lakebook', 104)`。

- [ ] **Step 4: Commit**

```bash
git add backend/api/yuque.py backend/main.py
git commit -m "feat(yuque): /api/yuque scan + import 接口（后台任务 + arxiv 间隔）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 6: 前端导入页

**Files:**
- Create: `frontend/src/api/yuque.ts`
- Create: `frontend/src/views/YuqueView.vue`
- Modify: `frontend/src/router/index.ts`
- Modify: `frontend/src/App.vue`

**Interfaces:**
- Consumes: `POST /api/yuque/scan`、`POST /api/yuque/import`、`TaskProgress` 组件、`useTasks`。

- [ ] **Step 1: 创建 `frontend/src/api/yuque.ts`**

```typescript
import { client } from './client'

export interface YuqueDoc { title: string; slug: string }
export interface YuqueBook { file: string; doc_count: number; docs: YuqueDoc[]; error?: string }

export async function scanYuque() {
  const r = await client.post('/api/yuque/scan')
  return r.data as { books: YuqueBook[]; count: number }
}

export async function importYuque(docs: { file: string; slug: string }[]) {
  const r = await client.post('/api/yuque/import', { docs })
  return r.data as { task_id: string; count: number }
}
```

- [ ] **Step 2: 创建 `frontend/src/views/YuqueView.vue`**

```vue
<template>
  <div style="max-width:900px;margin:20px auto">
    <h2>语雀导入</h2>
    <el-button type="primary" :loading="scanning" @click="scan">扫描语雀导出</el-button>
    <div v-if="books.length" style="margin-top:16px">
      <el-checkbox v-model="checkAll" :indeterminate="indeterminate" @change="onCheckAll">全选</el-checkbox>
      <div v-for="b in books" :key="b.file" style="margin-top:12px;border:1px solid #eee;padding:12px">
        <div style="font-weight:bold">{{ b.file }}（{{ b.doc_count }} 篇）</div>
        <el-checkbox-group v-model="selected" style="margin-top:8px">
          <div v-for="d in b.docs" :key="d.slug" style="margin:4px 0">
            <el-checkbox :label="`${b.file}|${d.slug}`">{{ d.title }}</el-checkbox>
          </div>
        </el-checkbox-group>
      </div>
      <el-button type="success" style="margin-top:16px" :disabled="!selected.length" @click="doImport">
        导入选中（{{ selected.length }}）
      </el-button>
    </div>
    <TaskProgress :kinds="['yuque_import']" />
  </div>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { scanYuque, importYuque, type YuqueBook } from '../api/yuque'
import { trackTask, useTasks } from '../stores/tasks'
import TaskProgress from '../components/TaskProgress.vue'

const scanning = ref(false)
const books = ref<YuqueBook[]>([])
const selected = ref<string[]>([])
const tasks = useTasks()

const allKeys = computed(() => books.value.flatMap(b => b.docs.map(d => `${b.file}|${d.slug}`)))
const checkAll = ref(false)
const indeterminate = computed(() => selected.value.length > 0 && selected.value.length < allKeys.value.length)

function onCheckAll(val: any) {
  selected.value = val ? allKeys.value : []
}
watch(selected, () => { checkAll.value = selected.value.length === allKeys.value.length })

async function scan() {
  scanning.value = true
  try {
    const r = await scanYuque()
    books.value = r.books
    selected.value = []
    ElMessage.success(`扫描到 ${r.count} 个 lakebook`)
  } catch (e: any) {
    ElMessage.error('扫描失败：' + (e.message || e))
  } finally { scanning.value = false }
}

async function doImport() {
  const docs = selected.value.map(k => {
    const [file, slug] = k.split('|')
    return { file, slug }
  })
  try {
    const r = await importYuque(docs)
    trackTask(r.task_id, 'yuque_import', `${r.count} 篇语雀笔记`)
    ElMessage.success(`已提交导入 ${r.count} 篇`)
  } catch (e: any) {
    ElMessage.error('导入失败：' + (e.message || e))
  }
}
</script>
```

- [ ] **Step 3: 加路由 `frontend/src/router/index.ts`**

在现有路由数组里加（仿 PapersView）：
```typescript
{ path: '/yuque', name: 'yuque', component: () => import('../views/YuqueView.vue') }
```

- [ ] **Step 4: 加导航 `frontend/src/App.vue`**

在导航菜单加一项（仿现有「论文」「arxiv」）：
```vue
<router-link to="/yuque">语雀导入</router-link>
```

- [ ] **Step 5: build 验证**

Run: `cd frontend && npm run build`
Expected: build PASS（vue-tsc 类型检查通过）

- [ ] **Step 6: Commit**

```bash
git add frontend/src/api/yuque.ts frontend/src/views/YuqueView.vue frontend/src/router/index.ts frontend/src/App.vue
git commit -m "feat(yuque): 前端导入页（扫描/勾选/导入 + TaskProgress）

Co-Authored-By: Claude Opus 4.8 <noreply@owtffssent.com>"
```

---

## Task 7: 端到端验证 + push

**Files:** 无（验证 + push）

- [ ] **Step 1: 全部非 e2e 测试**

Run: `cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_yuque_parser.py test_yuque_lakebook.py test_yuque_ingest.py test_graph_b3_pure.py test_tracing.py -v`
Expected: 全 PASS

- [ ] **Step 2: 启动前后端，手动 e2e（导入 1-2 篇真实笔记）**

```
后端: cd paper_agent && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8001
前端: cd frontend && npm run dev
```
浏览器 http://localhost:5173 → 「语雀导入」→ 扫描 → 勾 1-2 篇 → 导入 → 看 TaskProgress 进度。
Expected: 完成后去「论文」页看到新论文，去 http://localhost:3000/traces 看 `ingest_yuque` trace 含 arxiv_search/chunk/embed/llm_report/llm_keywords/graph span。arxiv 搜不到的标记 skipped。
（依赖 docker langfuse/MySQL/Qdrant 运行；arxiv 429 属环境非代码。）

- [ ] **Step 3: push develop-yuque-import（Clash 代理需开）**

```bash
git push -u origin develop-yuque-import
```

---

## Self-Review

- §1 背景（lakebook 结构）→ Task 1/2/3 实测验证 ✅
- §2 决策1 ingest_yuque 新管线 → Task 4 ✅
- §2 决策2 arxiv 搜元数据 → Task 4 ingest_yuque + Task 3 配置 ARXIV_SEARCH_INTERVAL ✅
- §2 决策3 语雀 md 当正文 → Task 1（HTML→md）+ Task 4（_md_txt_to_blocks）✅
- §2 决策4 报告语雀md+arxiv补缺 → Task 4 `report_input = 笔记+摘要` ✅
- §2 决策5 进图谱 keywords/entities from arxiv abstract → Task 4 ✅
- §2 决策6 纯结构识别标题 → Task 1 `_all_text_in_strong` ✅
- §2 决策7 向量入 paper_chunks → Task 4 embed_chunks ✅
- §2 决策8 间隔防 429 → Task 3 配置 + Task 5 `_run_import` sleep ✅
- §3 数据流 → Task 4 全步骤 ✅
- §4 模块（parser/lakebook/pipeline/api/前端）→ Task 1/2/4/5/6 ✅
- §5 配置 → Task 3 ✅
- §6 测试 → Task 1/2/4 + Step 2 e2e ✅
- §7 风险（Lake结构变化/搜不到率/图片外链/幂等/图片占比）→ Task 1 兜底 + Task 4 skipped + chunker `if content` 守卫 ✅

无 placeholder；类型一致（`ingest_yuque(title,md_text,slug,on_stage,tracer)` 全程统一；`html_to_md(body_html)->str`、`read_meta(path)->[{title,slug}]`、`read_doc_md(path,slug)->str`、`list_lakebooks(dir)->[{file,doc_count,docs}]` 一致）。
