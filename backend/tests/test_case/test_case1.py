# -*- coding: utf-8 -*-
"""case1 端到端验收：arxiv 下载论文 → MinerU 解析 → LLM 生成阅读报告 → 分块 + 向量化入 Qdrant。

输入（不写死 arxiv id）：论文自然语言名称 PAPER_NAME。
流程：
  1. LLM 把 PAPER_NAME 转为 arxiv API 检索 query（ti:"..." 语法）
  2. arxiv API 用该 query 召回 top-1 → 取元数据 + 下载 PDF（运行时由 arxiv id 派生文件名）
  3. MinerU 异步解析 → DataFrame(content/path/page_nums/type) + md 落盘 paper_md/
  4. 入 arxiv_papers（取 paper_id）
  5. LLM 七字段报告 → paper_analysis_reports
  6. LLM 抽 keywords/entities → graph_nodes
  7. 面包屑分块 → paper_chunks
  8. qwen3 向量化 chunk → Qdrant paper_chunks（回填 qdrant_point_id）
  9. 向量化 abstract → Qdrant paper_abstracts（ChunkMetadata，含 deepseek_report）

预期输出：
  - paper_md/<arxiv_id>.md 出现 MinerU 解析结果
  - MySQL 四表各落本篇数据：arxiv_papers / paper_analysis_reports / graph_nodes / paper_chunks
  - Qdrant：paper_chunks 有 chunk 向量（payload.content=原文）；paper_abstracts 有论文级向量

说明：
  - 真实 E2E：真实 LLM 生成 query + 真实 arxiv 下载 + 真实 MinerU(异步,~3min) + 真实 LLM + 真实向量化，慢且耗 token。
  - 不做隔离/收尾：使用 arxiv 真实 title 与由 arxiv id 派生的自然文件名，跑完数据留在知识库。
    管线幂等——重跑时 insert_paper 命中 filename 复用 paper_id，upsert_report/upsert_graph_node
    走 UPDATE，chunk_and_store 清旧重建，embed 复用/重生成 point，自愈补全。
  - 防错论文：LLM query 可能召回错论文（同曾因写死错 id 下到 multiplicative chaos 的教训），
    故下载前核对 arxiv 结果标题是否命中目标论文关键词，不符即 fail。
  - 标记 @pytest.mark.e2e：`-m "not e2e"` 跳过；未注册 marker 会有一条 benign 警告，
    需静音可在 pytest 配置加 `markers = e2e: 真实端到端用例(慢/耗 token)`。

运行：
  cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_case/test_case1.py -v -s
"""
import os
import re
import time
import urllib3
from pathlib import Path

import pytest
import requests
from openai import OpenAI
from qdrant_client import QdrantClient

import arxiv  # 外部依赖：arxiv 库（agent_env 已装）；其 download_pdf 用 urllib 会 2MB 截断，故 PDF 下载改用 _download_pdf_robust

from backend.ingest import parser, chunker, metadata, embed
from backend.db import mysql, qdrant
from backend.config import settings

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)  # verify=False 流式下载静音

PAPER_NAME = "Transformer: Attention is All You Need"   # 输入：论文自然语言名称（不写死 arxiv id）
# 目标论文标题关键词（用于核对 arxiv 召回是否命中，防止 LLM query 召回错论文）
TITLE_MUST_CONTAIN = ("attention", "all you need")
# 文件名/md 路径运行时由 arxiv 召回结果的 id 派生，见用例内


# ============================================================
# LLM 把论文名称转为 arxiv API 检索 query
# ============================================================
_QUERY_GEN_SYSTEM = """你是 arxiv 检索专家。把用户给的论文自然语言名称转换为 arxiv API 检索语法 query。

规则：
- 字段前缀：ti:(标题) abs:(摘要) au:(作者) cat:(分类) all:(全部字段)
- 精确短语用双引号，如 ti:"Attention is All You Need"
- 可用 AND / OR / ANDNOT 与括号组合
- 优先用 ti:"<论文核心标题>"；若名称含作者可额外 AND au:
- arxiv 标题检索大小写不敏感；去掉口语前缀（如 "Transformer:" "论文" "下载" 等），只保留论文真实标题
- 只输出一行 query，禁止解释、代码块、外层包裹引号

示例：
输入: Transformer: Attention is All You Need
输出: ti:"Attention is All You Need"
输入: DETR end-to-end object detection with transformers
输出: ti:"End-to-End Object Detection with Transformers"
输入: BERT 预训练语言模型
输出: ti:"BERT" AND abs:"pre-training"
"""


def _clean_query(q: str) -> str:
    q = (q or "").strip()
    q = q.replace("“", '"').replace("”", '"')   # 智能双引号→ASCII
    q = q.replace("‘", "'").replace("’", "'")
    q = re.sub(r'^```[a-zA-Z]*\s*', '', q)                 # 去首部代码围栏
    q = re.sub(r'\s*```$', '', q)                          # 去尾部代码围栏
    q = q.strip()
    if "\n" in q:                                          # 防尾部解释性文字，只取首行
        q = q.splitlines()[0].strip()
    return q


def llm_to_arxiv_query(paper_name: str) -> str:
    """用 LLM 把论文自然语言名称转为 arxiv API 检索 query（ti:/au:/abs: 语法）。"""
    c = OpenAI(base_url=settings.llm_api_base, api_key=settings.llm_api_key, timeout=60)
    r = c.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "system", "content": _QUERY_GEN_SYSTEM},
                  {"role": "user", "content": paper_name}],
    )
    q = _clean_query(r.choices[0].message.content or "")
    assert q and ":" in q, f"LLM 生成的 query 非法: {q!r}"
    return q


# ============================================================
# PDF 下载：requests 流式 + 重试 + 原子提交
# （本环境 urllib 直连会在 2MB 截断；复用 src/arxiv/search_download.download_pdf_robust 思路）
# ============================================================
def _download_pdf_robust(url: str, filepath: str, max_retries: int = 5) -> bool:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Accept": "application/pdf",
    }
    part = filepath + ".part"
    for attempt in range(max_retries):
        try:
            with requests.get(url, headers=headers, stream=True,
                              timeout=(10, 30), verify=False) as r:
                r.raise_for_status()
                total = int(r.headers.get("Content-Length") or 0)
                with open(part, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1048576):  # 1MB 块
                        if chunk:
                            f.write(chunk)
                            f.flush()
                got = os.path.getsize(part)
                if total and got < total:
                    raise IOError(f"truncated {got}/{total}")
            os.replace(part, filepath)   # 原子提交：完整才落到目标文件
            return True
        except Exception:
            time.sleep(2 ** attempt)
    try:
        os.remove(part)
    except OSError:
        pass
    return False


def _aid_from_entry(entry_id: str) -> str:
    """http://arxiv.org/abs/1706.03762v1 → 1706.03762（去版本号 vN）。"""
    tail = entry_id.rsplit("/", 1)[-1]
    return re.sub(r"v\d+$", "", tail)


def _arxiv_search_top1(query: str, max_results: int = 1, max_attempts: int = 5):
    """arxiv API 召回 top-1。arxiv export API 偶发 503/限流，库内置重试(3×3s)覆盖不足，
    故外加指数退避(5,15,30,60s)扛过 503 窗口；仍失败则真实 arxiv 宕机，向上抛错。"""
    client = arxiv.Client(page_size=10, delay_seconds=3, num_retries=3)
    search = arxiv.Search(query=query, max_results=max_results,
                          sort_by=arxiv.SortCriterion.Relevance)
    delay = 5
    last = None
    for _ in range(max_attempts):
        try:
            return list(client.results(search))
        except arxiv.HTTPError as e:
            last = e
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise AssertionError(f"arxiv API 多次重试仍失败(query={query!r}): {last}")


# ============================================================
# 就绪检查（非数据隔离）：服务/密钥不可用时 skip，避免 MinerU 宕机挂 5 分钟
# ============================================================
@pytest.fixture(autouse=True)
def _require_services():
    try:
        requests.get(settings.mineru_api, timeout=5)
    except Exception as e:
        pytest.skip(f"MinerU 不可用: {e}")
    try:
        QdrantClient(url=settings.qdrant_url, timeout=30).get_collections()
    except Exception as e:
        pytest.skip(f"Qdrant 不可用: {e}")
    if not (settings.llm_api_key and settings.embed_api_key):
        pytest.skip("缺少 LLM_API_KEY/EMBED_API_KEY（见 paper_agent/.env）")
    yield


# ============================================================
# case1：LLM query 驱动 arxiv 下载全链路（数据留在知识库，幂等可重跑）
# ============================================================
@pytest.mark.e2e
def test_case1_arxiv_llm_query_pipeline():
    # ---------- 1. LLM 把论文名称转为 arxiv query，召回并下载 ----------
    query = llm_to_arxiv_query(PAPER_NAME)
    results = _arxiv_search_top1(query)
    assert results, f"arxiv 用 LLM query「{query}」未召回任何论文"
    result = results[0]

    # 防错论文：核对召回标题命中目标关键词（同 2005.11972 写死错 id 的教训）
    title_low = (result.title or "").lower()
    assert all(tok in title_low for tok in TITLE_MUST_CONTAIN), \
        f"arxiv 召回论文与输入不符: query={query!r} title={result.title!r}"

    title = result.title
    abstract = result.summary.replace("\n", " ")
    authors = [a.name for a in result.authors]
    date = result.published.strftime("%Y-%m")
    pdf_url = result.pdf_url.replace("http://", "https://")

    # 文件名/md 路径运行时由 arxiv id 派生（不写死）
    aid = _aid_from_entry(result.entry_id)
    filename = f"{aid}.pdf"
    pdf_path = settings.paper_pdf_dir / filename
    md_path = settings.paper_md_dir / f"{aid}.md"

    settings.paper_pdf_dir.mkdir(parents=True, exist_ok=True)
    if not pdf_path.exists() or pdf_path.stat().st_size < 1_000_000:   # 缺失/过小则(重)下
        ok = _download_pdf_robust(pdf_url, str(pdf_path))
        assert ok, "arxiv PDF 下载失败（多次重试后仍截断/失败）"
    assert pdf_path.stat().st_size > 1_000_000, "PDF 过小，疑似残缺"

    # ---------- 2. MinerU 解析 → DataFrame + md 落盘 ----------
    df = parser.parse_pdf(pdf_path)              # save_md=True, save_images=True
    assert list(df.columns) == ["content", "path", "page_nums", "type"]
    assert len(df) > 0

    # 预期输出①：paper_md 出现 md 解析结果
    assert md_path.exists(), f"未落盘解析 md: {md_path}"
    md_text = md_path.read_text(encoding="utf-8")
    assert len(md_text) > 800, "MinerU 解析 md 过短"

    # ---------- 3. 入 arxiv_papers（取 paper_id）----------
    rec = mysql.insert_paper(filename=filename, title=title,
                             abstract=abstract, authors=authors,
                             date=date, pdf_url=pdf_url)
    paper_id = rec["id"]
    assert paper_id, "未取得 paper_id（insert_paper 失败）"
    # 首跑 created=True；重跑命中 filename 复用，created=False（幂等，符合预期）

    # ---------- 4. LLM 生成阅读报告 → paper_analysis_reports ----------
    report_obj = metadata.generate_report(md_text)
    assert report_obj is not None, "LLM 七字段报告生成失败"
    metadata.store_report(paper_id, report_obj)
    report = report_obj.model_dump()

    # ---------- 5. LLM 抽 keywords/entities → graph_nodes ----------
    ke = metadata.extract_keywords_entities(abstract)
    assert ke is not None, "keywords/entities 抽取失败"
    metadata.store_graph_node(paper_id, ke, abstract)

    # ---------- 6. 分块 → paper_chunks ----------
    n = chunker.chunk_and_store(df, paper_id)
    assert n >= 1, "未切出任何 chunk"

    # ---------- 7. 向量化 chunk → Qdrant paper_chunks（回填 qdrant_point_id）----------
    qdrant.ensure_collections()                 # 幂等：collection 缺失/维度不匹配则建
    embed.embed_chunks(paper_id)

    # ---------- 8. 向量化 abstract → Qdrant paper_abstracts（ChunkMetadata）----------
    paper = mysql.get_paper(paper_id)
    chunk_meta = embed.build_chunk_metadata(paper, report, ke.keywords, ke.entities)
    embed.embed_abstract(paper_id, chunk_meta)

    # ============================================================
    # 断言预期输出
    # ============================================================
    # ② arxiv_papers：一条
    p = mysql.get_paper(paper_id)
    assert p is not None and p["filename"] == filename
    assert p["title"] == title, "title 应为 arxiv 真实标题"
    assert p["abstract"], "arxiv_papers.abstract 为空"
    assert "arxiv.org" in (p["pdf_url"] or ""), "pdf_url 应为 arxiv 链接"

    # ③ paper_analysis_reports：一条（七字段齐全）
    rpt = mysql.get_report(paper_id)
    assert rpt is not None, "paper_analysis_reports 未落库"
    for f in mysql.REPORT_FIELDS:
        v = rpt.get(f)
        assert v is not None and str(v).strip(), f"报告字段 {f} 为空"

    # ④ graph_nodes：一条（top_keywords/top_entities/top_summary=abstract）
    gn = mysql.get_graph_node(paper_id)
    assert gn is not None, "graph_nodes 未落库"
    assert isinstance(gn["top_keywords"], list) and len(gn["top_keywords"]) >= 1, "top_keywords 为空"
    assert isinstance(gn["top_entities"], list) and len(gn["top_entities"]) >= 1, "top_entities 为空"
    assert gn["top_summary"], "top_summary(=abstract) 为空"

    # ⑤ paper_chunks：多条（chunk_index 连续从 0；已回填 qdrant_point_id）
    chunks = mysql.get_chunks(paper_id)
    assert len(chunks) == n
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks))), "chunk_index 应连续从 0"
    assert all(c["path"] for c in chunks), "chunk.path(面包屑) 不应为空"
    assert all(c["qdrant_point_id"] for c in chunks), "chunk 未回填 qdrant_point_id（向量化失败）"
    assert all(c["type"] in ("text", "image", "table") for c in chunks)

    # ⑥ Qdrant paper_chunks：向量可取回，payload.content 为原文
    sample = chunks[0]
    pt = qdrant.get_chunk_point(sample["qdrant_point_id"])
    assert pt is not None, "chunk 向量未入 Qdrant"
    assert pt.get("content") == sample["content"], "payload.content 应为原文(非拼 path 版)"
    assert pt.get("paper_id") == paper_id

    # ⑦ Qdrant paper_abstracts：论文级 ChunkMetadata（含 deepseek_report 七字段）
    ap = qdrant.get_abstract_point(paper_id)
    assert ap is not None, "abstract 向量未入 Qdrant"
    assert ap.get("title") == title, "abstract payload title 应为真实标题"
    assert ap.get("abstract"), "abstract payload 缺 abstract"
    dr = ap.get("deepseek_report")
    assert isinstance(dr, dict), "deepseek_report 应为 dict"
    assert all(dr.get(f) for f in mysql.REPORT_FIELDS), "deepseek_report 应含七字段"
