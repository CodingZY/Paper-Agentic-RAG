# -*- coding: utf-8 -*-
"""retrieve/router.py：四场景路由（query → collection/字段 + year 过滤 + 是否图扩展）。

对应 TEST_PLAN T4.3/T4.4 / README「常见任务适用场景」：
- lookup   找论文 / 领域脉络 / 年份过滤    → paper_abstracts(abstract_vector) + year 可过滤
- deepdive 单篇拆解 / 多篇对比 / 创新挖掘   → paper_abstracts，上下文取 deepseek_report 字段
- detail   找细节（公式/页码）             → paper_chunks(content_vector + Chunk.content)
- reasoning 推理 / 跨论文关联              → paper_abstracts(abstract_vector) + 图扩展

分类方式：
- classify_query（LLM，deepseek，JSON 输出）—— 真实场景用，对齐 README query_analyzer；
- classify_query_rules（关键词规则）—— LLM 不可用或需确定性测试时的兜底；
- route(query) 优先 LLM，失败/不可用降级规则，统一返回 scenario 配置 + year 过滤。
"""
import json
import re
from typing import Any, Dict, Optional

from openai import OpenAI

from ..config import settings

# ---- 四场景 → 检索配置 ----
# collection: 向量检索命中的 Qdrant collection
# vector_field: 该 collection 的向量字段
# context_field: 召回后取哪个字段作为上下文（deepdive 取 deepseek_report，detail 取 chunk content）
# year_filterable: 该场景是否允许 year 过滤（lookup / reasoning 在论文级可过滤）
# graph_expand: 是否启用图扩展（仅 reasoning）
SCENARIOS: Dict[str, Dict[str, Any]] = {
    "lookup":    {"collection": "paper_abstracts", "vector_field": "abstract_vector",
                  "context_field": "abstract", "year_filterable": True, "graph_expand": False},
    "deepdive":  {"collection": "paper_abstracts", "vector_field": "abstract_vector",
                  "context_field": "deepseek_report", "year_filterable": False, "graph_expand": False},
    "detail":    {"collection": "paper_chunks", "vector_field": "content_vector",
                  "context_field": "content", "year_filterable": False, "graph_expand": False},
    "reasoning": {"collection": "paper_abstracts", "vector_field": "abstract_vector",
                  "context_field": "abstract", "year_filterable": True, "graph_expand": True},
}


# ============================================================
# LLM 分类（JSON 输出）
# ============================================================
_CLASSIFY_SYSTEM = """你是论文检索意图分类器。把用户提问分为四类之一并提取年份过滤条件，严格返回 JSON：
{"query_type":"lookup|deepdive|detail|reasoning","year_min":<int|null>}
分类标准：
- lookup：找论文 / 领域脉络 / 里程碑 / 赛道热度 / 数据集清单（论文级，常含年份）
- deepdive：单篇拆解 / 多篇横向对比 / 创新挖掘 / ablation 设计逻辑 / 综述（用深度报告）
- detail：找细节（某页公式推导 / 某段细节 / 实验具体数值）→ chunk 级
- reasoning：跨论文推理 / 思想继承与分歧 / 哪些方法借鉴了某思想（需概念关联）
year_min：提问中出现的年份下限（如"近3年""2024以来"）；无年份返回 null。
只返回 JSON，禁止代码块标记与解释文字。"""


def _strip_fence(text: str) -> str:
    t = text.strip()
    t = re.sub(r'^```(?:json)?', '', t).strip()
    t = re.sub(r'```$', '', t).strip()
    return t


def classify_query(query: str) -> Dict[str, Any]:
    """LLM 分类 → {query_type, year_min}。失败抛异常（由 route 捕获降级）。"""
    c = OpenAI(base_url=settings.llm_api_base, api_key=settings.llm_api_key, timeout=60)
    r = c.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "system", "content": _CLASSIFY_SYSTEM},
                  {"role": "user", "content": query}],
    )
    raw = _strip_fence((r.choices[0].message.content or "").strip())
    data = json.loads(raw)
    qt = str(data.get("query_type", "lookup")).lower()
    if qt not in SCENARIOS:
        qt = "lookup"
    ym = data.get("year_min")
    return {"query_type": qt, "year_min": int(ym) if ym else None}


# ============================================================
# 规则兜底分类（确定性，供 LLM 不可用 / 单测）
# ============================================================
_YEAR_RE = re.compile(r'(20\d{2})')
_REASONING_HINTS = ("借鉴", "继承", "分歧", "演化", "演进", "哪些方法", "思想", "关联", "对比继承",
                    "如何演进", "脉络继承")
_DETAIL_HINTS = ("第", "页", "公式", "推导", "细节", "具体数值", "哪个公式", "哪一段")
_DEEPDIVE_HINTS = ("ablation", "消融", "拆解", "对比", "比较", "创新", "综述", "归纳", "分析报告",
                   "设计逻辑", "横纵向", "横向")


def classify_query_rules(query: str) -> Dict[str, Any]:
    """关键词规则分类 → {query_type, year_min}。确定性兜底。"""
    q = (query or "").lower()
    m = _YEAR_RE.search(query or "")
    year_min = int(m.group(1)) if m else None
    # 优先级：detail（页码/公式）> reasoning（思想继承）> deepdive（拆解/对比）> lookup
    if any(h in query for h in _DETAIL_HINTS) and ("页" in query or "公式" in query):
        return {"query_type": "detail", "year_min": year_min}
    if any(h in query for h in _REASONING_HINTS):
        return {"query_type": "reasoning", "year_min": year_min}
    if any(h in query for h in _DEEPDIVE_HINTS):
        return {"query_type": "deepdive", "year_min": year_min}
    return {"query_type": "lookup", "year_min": year_min}


# ============================================================
# 对外：route(query)
# ============================================================
def route(query: str, use_llm: bool = True) -> Dict[str, Any]:
    """路由 query → 场景配置 + year 过滤。

    :param use_llm: True 优先 LLM 分类（真实场景）；失败或 False 走规则兜底。
    :return: {query, query_type, scenario, collection, vector_field, context_field,
              year_filterable, graph_expand, year_min, classifier}
    """
    cls: Dict[str, Any]
    classifier = "rules"
    if use_llm and settings.llm_api_key:
        try:
            cls = classify_query(query)
            classifier = "llm"
        except Exception:
            cls = classify_query_rules(query)
    else:
        cls = classify_query_rules(query)

    qt = cls["query_type"]
    cfg = dict(SCENARIOS[qt])                 # 拷贝场景配置
    # 年份过滤仅在该场景允许时生效
    year_min = cls["year_min"] if cfg["year_filterable"] else None
    return {
        "query": query,
        "query_type": qt,
        "classifier": classifier,
        "scenario": qt,
        **cfg,
        "year_min": year_min,
    }


def scenario_config(query_type: str) -> Dict[str, Any]:
    """直接按 query_type 取场景配置（供已知类型时跳过分类）。"""
    return dict(SCENARIOS[(query_type or "lookup").lower()])
