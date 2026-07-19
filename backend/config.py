# -*- coding: utf-8 -*-
"""统一配置加载：读取 paper_agent/.env，集中暴露各模块需要的配置项。

设计要点：
- 在 paper_agent/.env 中维护真实密钥；本模块只负责加载与类型转换。
- EMBED_DIMENSIONS 是向量维度（qwen3-embedding-8b 原生 4096，支持 Matryoshka 截断），
  embed 代码必须把它透传到 embedding 请求的 dimensions 参数，否则与 Qdrant collection 不匹配。
"""
import os
from pathlib import Path
from dataclasses import dataclass
from dotenv import load_dotenv


def _project_root() -> Path:
    # backend/config.py -> backend -> paper_agent
    return Path(__file__).resolve().parent.parent


ENV_PATH = _project_root() / ".env"
# override=True：项目 .env 的值覆盖环境变量。原因：docker compose 的根 .env 会
# export 占位 LANGFUSE_* (pk-lf-xxxxxxxx / LANGFUSE_HOST=langfuse-web:3000 内网地址)
# 到环境，若 override=False 会遮蔽 paper_agent/.env 的真实 key → langfuse 401。
load_dotenv(ENV_PATH, override=True)


@dataclass
class Settings:
    # --- LLM / Embedding / Rerank ---
    llm_api_base: str
    llm_api_key: str
    llm_model: str
    embed_api_base: str
    embed_api_key: str
    embed_model: str
    embed_dimensions: int          # 关键：embedding 维度，须透传到请求 dimensions
    rerank_api_base: str
    rerank_api_key: str
    rerank_model: str

    # --- MySQL ---
    mysql_host: str
    mysql_port: int
    mysql_user: str
    mysql_password: str
    mysql_db: str

    # --- Qdrant ---
    qdrant_url: str

    # --- MinerU ---
    mineru_api: str

    # --- Tracing (langfuse) ---
    tracer_backend: str             # auto | langfuse | inprocess
    langfuse_base_url: str
    langfuse_public_key: str
    langfuse_secret_key: str

    # --- 语雀 Lakebook 导入 ---
    yuque_dir: Path
    arxiv_search_interval: int

    # --- 目录 ---
    project_root: Path
    paper_md_dir: Path             # MinerU 解析出的 md 落盘目录
    paper_pdf_dir: Path            # 下载的 arxiv PDF / 本地上传 PDF
    output_dir: Path               # 生成的综述/创新/实验设计 md
    notes_dir: Path                # 方法札记 md（front-matter + body）

    # --- chunk 参数（复用 src/chunk 面包屑+父子分块）---
    parent_size: int = 4096
    child_size: int = 384


def _int(v: str, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def get_settings() -> Settings:
    root = _project_root()
    return Settings(
        llm_api_base=os.getenv("LLM_API_BASE", ""),
        llm_api_key=os.getenv("LLM_API_KEY", ""),
        llm_model=os.getenv("LLM_MODEL", ""),
        embed_api_base=os.getenv("EMBED_API_BASE", ""),
        embed_api_key=os.getenv("EMBED_API_KEY", ""),
        embed_model=os.getenv("EMBED_MODEL", ""),
        embed_dimensions=_int(os.getenv("EMBED_DIMENSIONS"), 4096),
        rerank_api_base=os.getenv("RERANK_API_BASE", ""),
        rerank_api_key=os.getenv("RERANK_API_KEY", ""),
        rerank_model=os.getenv("RERANK_MODEL", ""),
        mysql_host=os.getenv("MYSQL_HOST", "localhost"),
        mysql_port=_int(os.getenv("MYSQL_PORT"), 3306),
        mysql_user=os.getenv("MYSQL_USER", "root"),
        mysql_password=os.getenv("MYSQL_PASSWORD", ""),
        mysql_db=os.getenv("MYSQL_DB", "research_agent_db"),
        qdrant_url=os.getenv("QDRANT_URL", "http://localhost:6333"),
        mineru_api=os.getenv("MINERU_API", "http://localhost:8000"),
        tracer_backend=os.getenv("TRACER_BACKEND", "auto"),
        langfuse_base_url=os.getenv("LANGFUSE_BASE_URL", "http://localhost:3000"),
        langfuse_public_key=os.getenv("LANGFUSE_PUBLIC_KEY", ""),
        langfuse_secret_key=os.getenv("LANGFUSE_SECRET_KEY", ""),
        yuque_dir=root / os.getenv("YUQUE_DIR", "yueque"),
        arxiv_search_interval=_int(os.getenv("ARXIV_SEARCH_INTERVAL"), 3),
        project_root=root,
        paper_md_dir=root / "paper_md",
        paper_pdf_dir=root / "paper_pdf",
        output_dir=root / "output",
        notes_dir=root / "notes",
    )


settings = get_settings()
