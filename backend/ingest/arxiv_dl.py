# -*- coding: utf-8 -*-
"""ingest/arxiv_dl.py：arxiv 检索 + 鲁棒下载（复用 case1 验证过的逻辑，模块化供 case2/管线复用）。

对应 README「arxiv 检索下载模块」。本环境 urllib 直连 arxiv 会在 2MB 截断，故 PDF 下载用
requests 流式 1MB 分块 + 指数退避重试 + 原子提交（.part→os.replace）。元数据走 arxiv 库。
不实连 arxiv 礼仪：page_size=10 / delay_seconds=3 / num_retries=3，外加 503 指数退避。
"""
import os
import re
import time
import urllib3
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import arxiv
import requests
from openai import OpenAI

from ..config import settings

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")


def _llm_client() -> OpenAI:
    return OpenAI(base_url=settings.llm_api_base, api_key=settings.llm_api_key, timeout=60)


def _aid_from_entry(entry_id: str) -> str:
    """http://arxiv.org/abs/1706.03762v1 → 1706.03762（去版本号 vN）。"""
    tail = entry_id.rsplit("/", 1)[-1]
    return re.sub(r"v\d+$", "", tail)


def download_pdf_robust(url: str, filepath: str, max_retries: int = 5) -> bool:
    """流式下载 PDF，1MB 分块 + 指数退避(2→4→8s) + 原子提交(.part→os.replace)。成功 True。"""
    headers = {"User-Agent": _UA, "Accept": "application/pdf"}
    part = filepath + ".part"
    for attempt in range(max_retries):
        try:
            with requests.get(url, headers=headers, stream=True,
                              timeout=(10, 30), verify=False) as r:
                r.raise_for_status()
                total = int(r.headers.get("Content-Length") or 0)
                with open(part, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1048576):
                        if chunk:
                            f.write(chunk); f.flush()
                got = os.path.getsize(part)
                if total and got < total:
                    raise IOError(f"truncated {got}/{total}")
            os.replace(part, filepath)
            return True
        except Exception:
            time.sleep(2 ** (attempt + 1))   # 指数退避：2→4→8s
    try:
        os.remove(part)                      # 全失败：清理残缺 .part
    except OSError:
        pass
    return False


def _client():
    return arxiv.Client(page_size=10, delay_seconds=3, num_retries=3)


def search_by_id(aid: str) -> Optional[arxiv.Result]:
    """按 arxiv id 直查（最稳复现）。返回单篇 Result 或 None。503 指数退避。"""
    search = arxiv.Search(id_list=[aid])
    delay, last = 5, None
    for _ in range(5):
        try:
            res = list(_client().results(search))
            return res[0] if res else None
        except arxiv.HTTPError as e:
            last = e; time.sleep(delay); delay = min(delay * 2, 60)
    raise AssertionError(f"arxiv id={aid} 多次重试仍失败: {last}")


def search_top1(query: str, max_results: int = 1) -> Optional[arxiv.Result]:
    """按 arxiv 检索式 query 召回 top-1（Relevance）。503 指数退避。"""
    search = arxiv.Search(query=query, max_results=max_results,
                          sort_by=arxiv.SortCriterion.Relevance)
    delay, last = 5, None
    for _ in range(5):
        try:
            res = list(_client().results(search))
            return res[0] if res else None
        except arxiv.HTTPError as e:
            last = e; time.sleep(delay); delay = min(delay * 2, 60)
    raise AssertionError(f"arxiv query={query!r} 多次重试仍失败: {last}")


def search_list(query: str, max_results: int = 10, cutoff_years: int = 3
                ) -> List[Dict[str, Any]]:
    """arXiv 检索（**不下载**），返回 cutoff 内新论文的 metadata 列表，供前端预览选择。

    与 search_and_download 同构（Client/排序/时间拦截一致），但不落盘 PDF、不 ingest。
    失败重试 503 退避；429/网络异常向上抛（前端展示错误）。
    """
    client = arxiv.Client(page_size=10, delay_seconds=3, num_retries=3)
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=cutoff_years * 365)
    search = arxiv.Search(query=query, max_results=max_results,
                          sort_by=arxiv.SortCriterion.SubmittedDate,
                          sort_order=arxiv.SortOrder.Descending)
    delay, last = 5, None
    for _ in range(5):
        try:
            out: List[Dict[str, Any]] = []
            for paper in client.results(search):
                if paper.published < cutoff_date:
                    break
                m = to_metadata(paper)
                out.append({
                    "aid": m["aid"], "title": m["title"], "abstract": m["abstract"],
                    "authors": m["authors"], "date": m["date"], "pdf_url": m["pdf_url"],
                    "published": paper.published.strftime("%Y-%m-%d"),
                    "filename": m["filename"],
                })
            return out
        except arxiv.HTTPError as e:
            last = e; time.sleep(delay); delay = min(delay * 2, 60)
    raise AssertionError(f"arxiv search_list query={query!r} 多次重试仍失败: {last}")


def to_metadata(result: arxiv.Result) -> dict:
    """arxiv.Result → 入库 metadata（filename 由 arxiv id 派生，对应 case1 文件名约定）。"""
    aid = _aid_from_entry(result.entry_id)
    return {
        "aid": aid,
        "filename": f"{aid}.pdf",
        "title": result.title,
        "abstract": (result.summary or "").replace("\n", " "),
        "authors": [a.name for a in result.authors],
        "date": result.published.strftime("%Y-%m"),
        "pdf_url": (result.pdf_url or "").replace("http://", "https://"),
    }


# ============================================================
# LLM 生成 arxiv 检索式 + search_and_download（T5.7.1 / T5.7.2）
# ============================================================
_QUERY_SYSTEM = """你是 arXiv 高级检索式生成器。把「用户提问 + 本地召回缺口」转成 arXiv 查询语法。

先判定提问类型，按对应策略构造检索式：

A. 综述/演进/介绍类（提问含「综述/review/演进/演化/介绍/简介/经典/发展/路线/里程碑/技术路线/总结/概览/landscape/overview/趋势」等）：
   这类需求要**先召回综述论文**，检索式必须含 `(ti:"survey" OR ti:"review" OR abs:"survey")`，再 AND 主题词。
   例「LLM 技术演进，介绍 3 个经典 LLM 和其架构」→
     `cat:cs.CL AND (ti:"survey" OR ti:"review" OR abs:"survey") AND (abs:"large language model" OR abs:"LLM") AND (abs:"architecture" OR abs:"Transformer")`
   例「近3年开放词汇目标检测技术路线演化」→
     `cat:cs.CV AND (ti:"survey" OR abs:"survey") AND (abs:"open vocabulary object detection" OR abs:"open-ended detection")`

B. 具体方法/术语类（直接问某技术/方法）：用核心术语构造。
   例「开放词汇目标检测最新方法」→
     `cat:cs.CV AND (ti:"open vocabulary object detection" OR abs:"open vocabulary object detection")`

规则：
1. 必须以分类限定开头，如 `cat:cs.CV` / `cat:cs.CL` / `cat:cs.LG` / `cat:cs.AI`，按提问领域选最贴切的 cs 子类。
2. 用 `ti:`（标题）和 `abs:`（摘要）字段 + `AND`/`OR` 布尔组合；多字段用括号明确优先级。
3. 英文术语；不直接复述用户中文原话，抽取/翻译成英文核心术语。
4. 只输出一行检索式，禁止解释、禁止引号包裹、禁止 markdown 代码块。
"""


def build_arxiv_query(question: str, gap: str = "",
                      use_llm: bool = True) -> str:
    """LLM 把「用户提问 + 本地缺口」转成 arxiv 查询语法（cat: + ti:/abs: + AND/OR），非原话直传。

    与 query_analyzer 的 `year>=当前-3` 在 cutoff_years=3 上对齐（检索时由 search_and_download 拦截）。
    LLM 失败时回退到规则式（从提问抽核心词构造 cat:cs.CV AND (ti:.. OR abs:..)）。
    """
    if use_llm and settings.llm_api_key:
        try:
            r = _llm_client().chat.completions.create(
                model=settings.llm_model,
                messages=[{"role": "system", "content": _QUERY_SYSTEM},
                          {"role": "user",
                           "content": f"用户提问：{question}\n本地召回缺口：{gap or '无'}"}])
            q = (r.choices[0].message.content or "").strip().strip('"').strip("'")
            if q and "cat:" in q:
                return q
        except Exception:
            pass
    # 规则回退：抽提问中的英文/核心词构造检索式（综述类优先 survey）
    survey_hints = ("综述", "演进", "演化", "介绍", "简介", "经典", "路线",
                    "里程碑", "总结", "概览", "趋势", "survey", "review", "overview")
    is_survey = any(h in question.lower() for h in survey_hints)
    words = re.findall(r"[A-Za-z]{2,}", question)
    core = " ".join(dict.fromkeys(w.lower() for w in words))[:80] or "large language model"
    # LLM/综述 类别猜测：含 LLM/language/语言 → cs.CL，含 vision/检测/图像 → cs.CV，否则 cs.CL
    cat = "cs.CL" if any(t in question.lower() for t in ("llm", "语言", "language", "模型")) else "cs.CV"
    if is_survey:
        return f'{cat} AND (ti:"survey" OR ti:"review" OR abs:"survey") AND (abs:"{core}")'
    return f'{cat} AND (ti:"{core}" OR abs:"{core}")'


def search_and_download(query: str, max_results: int = 10, cutoff_years: int = 3,
                        output_dir: Optional[str] = None) -> List[arxiv.Result]:
    """arXiv 检索 + 下载 PDF（cutoff 内新论文）。

    - Client: page_size=10 / delay_seconds=3 / num_retries=3；Search 按 SubmittedDate 倒序。
    - 时间拦截：cutoff_date = now - cutoff_years*365天；结果按时间倒序，遇早于截止日即 break，
      后续不再处理（TEST_PLAN T5.7.2）。
    - 对 cutoff 内论文：下载 PDF 到 output_dir（默认 paper_pdf/），返回 arxiv.Result 列表。
      下载后由调用方（agent arxiv_tool_node）对每个 result 跑 pipeline.ingest_arxiv_paper 完整入库。
    """
    client = arxiv.Client(page_size=10, delay_seconds=3, num_retries=3)
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=cutoff_years * 365)
    search = arxiv.Search(query=query, max_results=max_results,
                          sort_by=arxiv.SortCriterion.SubmittedDate,
                          sort_order=arxiv.SortOrder.Descending)

    if output_dir is None:
        output_dir = str(settings.paper_pdf_dir)
    os.makedirs(output_dir, exist_ok=True)

    results: List[arxiv.Result] = []
    for paper in client.results(search):
        if paper.published < cutoff_date:
            break                       # 时间倒序，后续更旧 → 不再处理
        meta = to_metadata(paper)
        pdf_path = os.path.join(output_dir, meta["filename"])
        if not (os.path.exists(pdf_path) and os.path.getsize(pdf_path) > 1_000_000):
            download_pdf_robust(meta["pdf_url"], pdf_path)
        results.append(paper)
    return results


# ============================================================
# 标题相似度（v2：预检匹配校验，防 arxiv 相关性检索错配）
# ============================================================


def normalize_title(t: str) -> str:
    """标题归一化：去所有非字母数字字符 + 小写。如 'OV-DETR：Open-Vocab' → 'ovdetropenvocab'。"""
    if not t:
        return ""
    return re.sub(r"[^A-Za-z0-9]", "", t).lower()


def title_match(a: str, b: str, threshold: float = 0.6) -> bool:
    """归一化 token 重叠率 ≥ threshold 算匹配。

    token = 归一化后按大小写边界/常见词长切的粗粒度 token（这里用归一化字符串的
    字符级 ngram 过粗，改用：归一化后按英文原词切分再归一化比较）。
    实现：取原标题的英文单词（[A-Za-z]+），小写，集合化；重叠率 = |A∩B|/|A∪B|（Jaccard）。
    """
    if not a or not b:
        return False
    ta = set(w.lower() for w in re.findall(r"[A-Za-z]+", a) if len(w) >= 2)
    tb = set(w.lower() for w in re.findall(r"[A-Za-z]+", b) if len(w) >= 2)
    if not ta or not tb:
        return False
    inter = ta & tb
    union = ta | tb
    return (len(inter) / len(union)) >= threshold
