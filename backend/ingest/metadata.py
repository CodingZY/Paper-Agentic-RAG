# -*- coding: utf-8 -*-
"""ingest/metadata.py：LLM 生成结构化报告 + 抽取 keywords/entities。

对应 TEST_PLAN：
- T2.4 LLM 七字段 → paper_analysis_reports（deepseek_report 的关系库镜像）
- T2.5 LLM 抽 keywords/entities → graph_nodes（top_keywords/top_entities/top_summary=abstract）

复用 src/arxiv/deepseek_analyzer.py 的 prompt 与清洗思路（Pydantic 字段校验、列表/字典归一为字符串）。
LLM 须在向量化之前完成（README「元数据与结构化报告的流程顺序」）。
"""
import json
import re
from typing import Optional, Dict, Any, List

from openai import OpenAI
from pydantic import BaseModel, Field, field_validator
from typing import Any

from ..config import settings
from ..db import mysql


# ============================================================
# 七字段结构化报告（paper_analysis_reports）
# ============================================================
class AnalysisReport(BaseModel):
    research_question: str = Field(description="研究问题")
    solved_problem: str = Field(description="解决什么问题")
    core_method: str = Field(description="核心方法")
    datasets_used: str = Field(description="使用的数据集")
    limitations: str = Field(description="局限性")
    experimental_results: str = Field(description="实验结果")
    key_conclusions: str = Field(description="关键结论")

    @field_validator('*', mode='before')
    @classmethod
    def _to_str(cls, value: Any) -> str:
        if isinstance(value, list):
            return "; ".join(str(x).strip() for x in value if x)
        if isinstance(value, dict):
            return json.dumps(value, ensure_ascii=False)
        if value is None:
            return "未明确提及"
        return str(value).strip()


_REPORT_SYSTEM = """你是一个计算机视觉顶会研究者，请分析以下论文内容并输出 JSON 报告。
请展现极高的工程素养与学术严谨性，对上述论文进行深度解构。提取出客观、扎实、绝无事实幻觉的结构化报告。

# 输出规范:
你必须并且只能返回一个合法的 JSON 字符串。禁止包含任何 markdown 代码块标记（如 ```json），禁止包含任何前后寒暄或解释性文字。
JSON 格式的键（Key）必须与以下定义严格一致：
- research_question: 研究问题
- solved_problem: 解决什么问题
- core_method: 核心方法
- datasets_used: 使用的数据集
- limitations: 局限性
- experimental_results: 实验结果
- key_conclusions: 关键结论"""


def _client() -> OpenAI:
    return OpenAI(base_url=settings.llm_api_base, api_key=settings.llm_api_key, timeout=300)


def _strip_code_fence(text: str) -> str:
    t = text.strip()
    t = re.sub(r'^```(?:json)?', '', t).strip()
    t = re.sub(r'```$', '', t).strip()
    return t


def generate_report(md_text: str) -> Optional[AnalysisReport]:
    """对解析后的论文 md 跑 LLM 结构化分析，返回七字段。"""
    if not md_text or not md_text.strip():
        return None
    # 截断过长内容，避免超上下文
    text = md_text[:50000]
    c = _client()
    r = c.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "system", "content": _REPORT_SYSTEM},
                  {"role": "user", "content": f"请分析以下论文内容并输出 JSON 报告:\n{text}"}],
    )
    raw = (r.choices[0].message.content or "").strip()
    data = json.loads(_strip_code_fence(raw))
    return AnalysisReport(**data)


def store_report(paper_id: int, report: AnalysisReport) -> bool:
    """落 paper_analysis_reports（paper_id 唯一幂等）。"""
    return mysql.upsert_report(paper_id, report.model_dump())


def report_to_dict(report: AnalysisReport) -> Dict[str, Any]:
    return report.model_dump()


# ============================================================
# LLM 抽 keywords/entities（graph_nodes + ChunkMetadata）
# ============================================================
_KE_SYSTEM = """从给定论文摘要中抽取关键词与类型化实体，严格返回 JSON：
{
  "keywords": ["关键词1", "关键词2", ...],          // 5-10 个核心关键词
  "entities": [                                       // 5-10 个类型化实体
    {"name": "CLIP", "type": "method"},
    {"name": "COCO", "type": "dataset"}
  ]
}
只返回合法 JSON，禁止代码块标记与解释文字。"""


class KeywordsEntities(BaseModel):
    keywords: List[str]
    entities: List[Dict[str, str]]


def extract_keywords_entities(abstract: str) -> Optional[KeywordsEntities]:
    """从 abstract 抽 keywords + 类型化 entities。"""
    if not abstract or not abstract.strip():
        return None
    c = _client()
    r = c.chat.completions.create(
        model=settings.llm_model,
        messages=[{"role": "system", "content": _KE_SYSTEM},
                  {"role": "user", "content": f"摘要：\n{abstract[:4000]}"}],
    )
    raw = _strip_code_fence((r.choices[0].message.content or "").strip())
    return KeywordsEntities(**json.loads(raw))


def store_graph_node(paper_id: int, ke: KeywordsEntities, abstract: str) -> bool:
    """落 graph_nodes（top_keywords/top_entities/top_summary=abstract，paper_id 唯一幂等）。"""
    return mysql.upsert_graph_node(
        paper_id, ke.keywords,
        [e if isinstance(e, dict) else {"name": str(e), "type": "other"} for e in ke.entities],
        abstract,
    )
