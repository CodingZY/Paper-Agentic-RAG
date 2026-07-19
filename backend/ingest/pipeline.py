# -*- coding: utf-8 -*-
"""ingest/pipeline.py：单篇论文完整入库管线（解析→LLM报告→keywords/entities→分块→向量化→节点）。

对应 README「元数据与结构化报告的流程顺序」+ case1 E2E，模块化供 case2（TEST_PLAN T4.0.1）复用。
连边（graph_edges）跨论文，由 build_graph(paper_ids) 在多篇都入库后统一建，故本模块不建边。

幂等：若该论文已「完整入库」（有报告 + 节点 + chunk + Qdrant abstract point），重跑直接跳过返回
已有 paper_id，不重复消耗 token/算力（对齐 README「入库去重」）。
"""
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable

import arxiv

from ..config import settings
from ..db import mysql, qdrant
from . import parser, metadata, embed, chunker, graph
from . import arxiv_dl

logger = logging.getLogger("paper_agent.pipeline")


def _is_complete(paper_id: int) -> bool:
    """是否已完整入库（报告+节点+chunk+Qdrant abstract point 齐全）。"""
    if mysql.get_report(paper_id) is None:
        return False
    if mysql.get_graph_node(paper_id) is None:
        return False
    if not mysql.get_chunks(paper_id):
        return False
    if qdrant.get_abstract_point(paper_id) is None:
        return False
    return True


def ingest_local_file(path, force: bool = False,
                       on_stage: Optional[Callable[[str, str], None]] = None,
                       tracer=None) -> Dict[str, Any]:
    """本地上传 PDF/MD/TXT 完整入库管线（不建边，README「本地上传」+ T1.6 abstract 来源）。

    :param path: 本地文件路径（PDF 走 MinerU；MD/TXT 直读）。
    :param force: True 则即使已完整也重跑。
    :param on_stage: 可选进度回调 fn(stage, msg)，供上传异步任务上报状态机阶段。
    :param tracer: 可选 langfuse tracer，各耗时段旁路埋 span（不影响 on_stage 状态机）。
    :return: {"paper_id","filename","skipped","chunks","title"}。

    流程：解析(parse_file，md 落 paper_md/<stem>.md) → 提取 title/abstract(T1.6)
      → LLM 七字段报告 → 抽 keywords/entities → 分块 → 向量化入 Qdrant。
    pdf_url 存 `local://<filename>`；date 置空（year 过滤对本地来源不适用）。
    """
    path = Path(path)
    filename = path.name

    def _stage(stage: str, msg: str = ""):
        if on_stage:
            try:
                on_stage(stage, msg)
            except Exception:
                pass

    def _span(name: str):
        """开始一个耗时段 span（调用方 finally 里 finish）。tracer=None 时返回 None。"""
        if tracer is not None:
            return tracer.span(name)
        return None

    # ---- 幂等去重门（filename 唯一）----
    existing = mysql.get_paper_by_filename(filename)
    if existing and not force and _is_complete(existing["id"]):
        logger.info("ingest_local 跳过(已完整入库): %s -> paper_id=%s", filename, existing["id"])
        _stage("done", "已完整入库，跳过")
        if tracer is not None:
            sp = tracer.span("skip"); sp.record(skipped=True, existing_paper_id=existing["id"]); sp.finish()
        return {"paper_id": existing["id"], "filename": filename, "skipped": True,
                "chunks": len(mysql.get_chunks(existing["id"])),
                "title": existing.get("title", "")}

    # ---- 解析（PDF→MinerU；MD/TXT 直读）----
    _stage("parsing", "解析文档中…")
    sp = _span("parse")
    try:
        df = parser.parse_file(path)
    finally:
        if sp: sp.finish()
    md_path = settings.paper_md_dir / f"{path.stem}.md"
    md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""

    # ---- 本地提取 title/abstract（T1.6，arxiv 来源不走此）----
    ta = parser.extract_title_abstract(df)
    title = ta.get("title") or path.stem
    abstract = ta.get("abstract") or ""

    # ---- 入 arxiv_papers（幂等，pdf_url=local://）----
    _stage("analyzing", "LLM 结构化分析中…")
    rec = mysql.insert_paper(filename=filename, title=title, abstract=abstract,
                             authors="[]", date="", pdf_url=f"local://{filename}")
    paper_id = rec["id"]
    paper = mysql.get_paper(paper_id)

    # ---- LLM 七字段报告 ----
    sp = _span("llm_report")
    try:
        report_obj = metadata.generate_report(md_text)
    finally:
        if sp: sp.finish()
    if report_obj is None:
        logger.warning("ingest_local: LLM 报告生成失败 %s，继续（deepseek_report 缺失）", filename)
    else:
        metadata.store_report(paper_id, report_obj)
    report = report_obj.model_dump() if report_obj else {}

    # ---- LLM 抽 keywords/entities → graph_nodes ----
    _stage("extracting", "抽取关键词/实体…")
    sp = _span("llm_keywords")
    try:
        ke = metadata.extract_keywords_entities(abstract)
    finally:
        if sp: sp.finish()
    if ke is None:
        logger.warning("ingest_local: keywords/entities 抽取失败 %s", filename)
        ke = metadata.KeywordsEntities(top_keywords=[], top_entities=[])  # 容灾占位
    metadata.store_graph_node(paper_id, ke, abstract)

    # ---- 分块 → paper_chunks ----
    _stage("chunking", "分块入库中…")
    sp = _span("chunk")
    try:
        n = chunker.chunk_and_store(df, paper_id)
    finally:
        if sp: sp.finish()

    # ---- 向量化 chunk + abstract 入 Qdrant ----
    _stage("embedding", "向量化入库中…")
    sp = _span("embed")
    try:
        qdrant.ensure_collections()
        embed.embed_chunks(paper_id)
        chunk_meta = embed.build_chunk_metadata(paper, report, ke.keywords, ke.entities)
        embed.embed_abstract(paper_id, chunk_meta)
    finally:
        if sp: sp.finish()

    _stage("done", f"入库完成，{n} chunks")
    logger.info("ingest_local 完成: %s -> paper_id=%s chunks=%s", filename, paper_id, n)
    return {"paper_id": paper_id, "filename": filename, "skipped": False,
            "chunks": n, "title": title}


def ingest_arxiv_paper(result: arxiv.Result, force: bool = False,
                       on_stage: Optional[Callable[[str, str], None]] = None,
                       tracer=None) -> Dict[str, Any]:
    """对一篇 arxiv 论文跑完整入库管线（不建边）。

    :param result: arxiv_dl.search_by_id/search_top1 的 arxiv.Result。
    :param force: True 则即使已完整也重跑（强制刷新）。
    :param on_stage: 可选进度回调 fn(stage, msg)（与 ingest_local_file 同构）。
    :param tracer: 可选 langfuse tracer，各耗时段旁路埋 span。
    :return: {"paper_id","filename","skipped","chunks","title"}。
    """
    meta = arxiv_dl.to_metadata(result)
    aid, filename = meta["aid"], meta["filename"]

    def _stage(stage: str, msg: str = ""):
        if on_stage:
            try:
                on_stage(stage, msg)
            except Exception:
                pass

    def _span(name: str):
        return tracer.span(name) if tracer is not None else None

    # ---- 幂等去重门 ----
    existing = mysql.get_paper_by_filename(filename)
    if existing and not force and _is_complete(existing["id"]):
        logger.info("ingest 跳过(已完整入库): %s -> paper_id=%s", filename, existing["id"])
        if on_stage:
            _stage("done", "已完整入库，跳过")
        if tracer is not None:
            sp = tracer.span("skip"); sp.record(skipped=True, existing_paper_id=existing["id"]); sp.finish()
        return {"paper_id": existing["id"], "filename": filename, "skipped": True,
                "chunks": len(mysql.get_chunks(existing["id"])), "title": meta["title"]}

    # ---- 下载 PDF（缺失/过小则下）----
    _stage("downloading", "下载 PDF…")
    settings.paper_pdf_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = settings.paper_pdf_dir / filename
    sp = _span("download")
    try:
        if not pdf_path.exists() or pdf_path.stat().st_size < 1_000_000:
            ok = arxiv_dl.download_pdf_robust(meta["pdf_url"], str(pdf_path))
            if not ok:
                raise RuntimeError(f"arxiv PDF 下载失败: {meta['pdf_url']}")
    finally:
        if sp: sp.finish()
    assert pdf_path.stat().st_size > 1_000_000, "PDF 过小，疑似残缺"

    # ---- 解析（MinerU）----
    _stage("parsing", "解析中…")
    sp = _span("parse")
    try:
        df = parser.parse_pdf(pdf_path)                 # 落 md 到 paper_md/<aid>.md
    finally:
        if sp: sp.finish()
    md_path = settings.paper_md_dir / f"{aid}.md"
    md_text = md_path.read_text(encoding="utf-8") if md_path.exists() else ""

    # ---- 入 arxiv_papers（幂等）----
    _stage("analyzing", "LLM 结构化分析中…")
    rec = mysql.insert_paper(filename=filename, title=meta["title"],
                             abstract=meta["abstract"], authors=meta["authors"],
                             date=meta["date"], pdf_url=meta["pdf_url"])
    paper_id = rec["id"]
    paper = mysql.get_paper(paper_id)

    # ---- LLM 七字段报告 ----
    sp = _span("llm_report")
    try:
        report_obj = metadata.generate_report(md_text)
    finally:
        if sp: sp.finish()
    if report_obj is None:
        raise RuntimeError(f"LLM 七字段报告生成失败: {filename}")
    metadata.store_report(paper_id, report_obj)
    report = report_obj.model_dump()

    # ---- LLM 抽 keywords/entities → graph_nodes ----
    _stage("extracting", "抽取关键词/实体…")
    sp = _span("llm_keywords")
    try:
        ke = metadata.extract_keywords_entities(meta["abstract"])
    finally:
        if sp: sp.finish()
    if ke is None:
        raise RuntimeError(f"keywords/entities 抽取失败: {filename}")
    metadata.store_graph_node(paper_id, ke, meta["abstract"])

    # ---- 分块 → paper_chunks ----
    _stage("chunking", "分块入库中…")
    sp = _span("chunk")
    try:
        n = chunker.chunk_and_store(df, paper_id)
    finally:
        if sp: sp.finish()

    # ---- 向量化 chunk + abstract 入 Qdrant ----
    _stage("embedding", "向量化入库中…")
    sp = _span("embed")
    try:
        qdrant.ensure_collections()
        embed.embed_chunks(paper_id)
        chunk_meta = embed.build_chunk_metadata(paper, report, ke.keywords, ke.entities)
        embed.embed_abstract(paper_id, chunk_meta)
    finally:
        if sp: sp.finish()

    _stage("done", f"入库完成，{n} chunks")
    logger.info("ingest 完成: %s -> paper_id=%s chunks=%s", filename, paper_id, n)
    return {"paper_id": paper_id, "filename": filename, "skipped": False,
            "chunks": n, "title": meta["title"]}


def build_graph(paper_ids: List[int],
                cos_threshold: float = graph.OPERATIONAL_WEIGHT_THRESHOLD,
                alpha: float = graph.SEMANTIC_ALPHA) -> int:
    """对给定多篇论文统一建跨文档连边（B3 语义化，见 README「语义化连边 B3」：
    weight = α·paper_cos + (1-α)·entity_cos，weight≥cos_threshold 才连边；实体向量预热缓存。

    默认阈值走 graph.OPERATIONAL_WEIGHT_THRESHOLD(=COS_THRESHOLD=0.55)，case2 校准后改常量即可。
    返回写入边数。
    """
    return graph.build_edges(paper_ids=paper_ids, cos_threshold=cos_threshold, alpha=alpha)


def ingest_yuque(title: str, md_text: str, slug: str,
                 on_stage: Optional[Callable[[str, str], None]] = None,
                 tracer=None,
                 aid: Optional[str] = None) -> Dict[str, Any]:
    """语雀笔记 → 论文入库：arxiv 搜元数据（不下载PDF/不MinerU）+ 语雀md当正文。

    :param title: 论文题（= 语雀文档标题）。
    :param md_text: 语雀 Lake HTML 转出的 md（yuque_parser.html_to_md）。
    :param slug: 语雀文档 slug，作为 filename（幂等去重）。
    :param aid: 给定则用 search_by_id 精确取（确认后的最终匹配），None 则用 search_top1(title)。
    :return: {"paper_id","slug","skipped","chunks","reason?"}。skipped=True 表示 arxiv 未找到。
    """
    def _stage(stage: str, msg: str = ""):
        if on_stage:
            try:
                on_stage(stage, msg)
            except Exception:
                pass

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
            try:
                result = arxiv_dl.search_top1(title)
            except (AssertionError, Exception) as e:
                logger.warning("ingest_yuque search_top1(%s) 失败: %s", title, e)
                result = None
    finally:
        if sp:
            sp.finish()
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
        import pandas as _pd
        blocks = parser._md_txt_to_blocks(md_text)
        rows = parser._sections_from_blocks(blocks)
        df = _pd.DataFrame(rows, columns=["content", "path", "page_nums", "type"])
        n = chunker.chunk_and_store(df, paper_id)
    finally:
        if sp:
            sp.finish()

    # ---- 向量化 chunk ----
    _stage("embedding", "向量化中…")
    sp = _span("embed")
    try:
        qdrant.ensure_collections()
        embed.embed_chunks(paper_id)
    finally:
        if sp:
            sp.finish()

    # ---- LLM 七字段报告（主体语雀 md + arxiv abstract 补缺）----
    _stage("reporting", "LLM 生成报告…")
    sp = _span("llm_report")
    try:
        report_input = f"论文阅读笔记：\n{md_text}\n\narxiv 摘要（补充信息）：\n{meta.get('abstract', '')}"
        report_obj = metadata.generate_report(report_input)
    finally:
        if sp:
            sp.finish()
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
        if sp:
            sp.finish()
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
        if sp:
            sp.finish()

    _stage("done", f"入库完成，{n} chunks")
    logger.info("ingest_yuque 完成: %s -> paper_id=%s chunks=%s", slug, paper_id, n)
    return {"paper_id": paper_id, "slug": slug, "skipped": False, "chunks": n}
