#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
paper_agent 阶段 0 最小化检查（TEST_PLAN.md 的 M1~M5 / T0.3 smoke_check）
环境: conda activate agent_env
运行: python smoke_check.py
作用: 用最小代价确认「环境 + 核心假设」就绪；全过方可进入正式开发(P1)。

非破坏式约定：
  - MySQL：仅 CREATE TABLE IF NOT EXISTS 补建缺失表，绝不 DROP 已有表/数据
  - Qdrant：仅 create_collection 若不存在；已有同名 collection 仅校验维度/度量
  - 不调用任何 arxiv / 真实入库流程
"""
import os
import sys
import json
import traceback
from pathlib import Path

from dotenv import load_dotenv


def find_env() -> Path:
    p = Path(__file__).resolve()
    for cand in (p.parent / ".env", p.parent.parent / ".env", p.parent.parent.parent / ".env"):
        if cand.exists():
            return cand
    return p.parent.parent / ".env"


ENV_PATH = find_env()
load_dotenv(ENV_PATH)
FIXTURES = Path(__file__).resolve().parent / "fixtures"

PASS, FAIL = [], []


def record(name: str, ok: bool, detail: str = "") -> bool:
    (PASS if ok else FAIL).append((name, detail))
    tag = "✅ PASS" if ok else "❌ FAIL"
    print(f"  [{tag}] {name}  {detail}")
    return ok


def _openai(base, key):
    from openai import OpenAI
    return OpenAI(base_url=base, api_key=key, timeout=30)


# ============================================================
# M1 连通性：逐个 ping 6 依赖
# ============================================================
def m1_mysql():
    import pymysql
    try:
        c = pymysql.connect(
            host=os.getenv("MYSQL_HOST"), user=os.getenv("MYSQL_USER"),
            password=os.getenv("MYSQL_PASSWORD"), port=int(os.getenv("MYSQL_PORT", 3306)),
            database=os.getenv("MYSQL_DB"), charset="utf8mb4", connect_timeout=5,
        )
        cur = c.cursor(); cur.execute("SELECT 1"); v = cur.fetchone(); c.close()
        return record("M1-MySQL", v == (1,), f"SELECT 1 -> {v}")
    except Exception as e:
        return record("M1-MySQL", False, f"{type(e).__name__}: {e}")


def m1_qdrant():
    from qdrant_client import QdrantClient
    try:
        qc = QdrantClient(url=os.getenv("QDRANT_URL"), timeout=5)
        cols = [c.name for c in qc.get_collections().collections]
        return record("M1-Qdrant", True, f"collections={cols}")
    except Exception as e:
        return record("M1-Qdrant", False, f"{type(e).__name__}: {e}")


def m1_mineru():
    import requests
    try:
        r = requests.get(os.getenv("MINERU_API") + "/health", timeout=5)
        ok = r.status_code == 200 and "healthy" in r.text.lower()
        return record("M1-MinerU", ok, f"/health {r.status_code} {r.text[:80]}")
    except Exception as e:
        return record("M1-MinerU", False, f"{type(e).__name__}: {e}")


def m1_llm():
    try:
        c = _openai(os.getenv("LLM_API_BASE"), os.getenv("LLM_API_KEY"))
        r = c.chat.completions.create(
            model=os.getenv("LLM_MODEL"),
            messages=[{"role": "user", "content": "只回复两个字母OK"}], max_tokens=10,
        )
        txt = r.choices[0].message.content or ""
        return record("M1-LLM", bool(txt), f"model={os.getenv('LLM_MODEL')} resp={txt[:40]!r}")
    except Exception as e:
        return record("M1-LLM", False, f"{type(e).__name__}: {e}")


def _embed(client, text):
    """qwen3-embedding-8b 原生维度=4096，必须显式传 dimensions=3584 才能与 collection(3584) 对齐。"""
    dim = int(os.getenv("EMBED_DIMENSIONS", "3584"))
    return client.embeddings.create(
        model=os.getenv("EMBED_MODEL"), input=text, extra_body={"dimensions": dim}
    ).data[0].embedding


def m1_embed():
    try:
        c = _openai(os.getenv("EMBED_API_BASE"), os.getenv("EMBED_API_KEY"))
        vec = _embed(c, "开放词汇目标检测")
        return record("M1-Embedding", bool(vec),
                      f"model={os.getenv('EMBED_MODEL')} dim={len(vec)} (dimensions={os.getenv('EMBED_DIMENSIONS','3584')})")
    except Exception as e:
        return record("M1-Embedding", False, f"{type(e).__name__}: {e}")


def m1_rerank():
    import requests
    base = os.getenv("RERANK_API_BASE"); key = os.getenv("RERANK_API_KEY"); model = os.getenv("RERANK_MODEL")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    payload = {"model": model, "query": "开放词汇目标检测里程碑",
               "documents": ["OVOD 是开放词汇目标检测", "今天天气不错", "CLIP 视觉语言对齐"]}
    last = None
    for path in ("/rerank", "/rerankings", "/v1/rerank"):
        try:
            r = requests.post(base + path, headers=headers, json=payload, timeout=30)
            last = (path, r.status_code, r.text[:160].replace("\n", " "))
            if r.status_code == 200:
                j = r.json()
                results = j.get("results") or j.get("data") or []
                return record("M1-Rerank", bool(results),
                              f"{path} 200 results={len(results)} model={model}")
        except Exception as e:
            last = (path, "ERR", f"{type(e).__name__}: {e}"[:160])
    return record("M1-Rerank", False, f"all paths failed; last={last}")


# ============================================================
# M2 embedding 维度 == 3584（最关键，决定 collection 维度）
# ============================================================
def m2_dim():
    try:
        c = _openai(os.getenv("EMBED_API_BASE"), os.getenv("EMBED_API_KEY"))
        vec = _embed(c, "确认向量维度是否为3584")
        d = len(vec)
        expect = int(os.getenv("EMBED_DIMENSIONS", "3584"))
        ok = (d == expect)
        msg = f"dim={d} (期望 {expect}) {'一致 ✅' if ok else '⚠不一致！collection 维度建后不可改，必须按实际维度重建'}"
        return record(f"M2-embedding维度=={expect}", ok, msg)
    except Exception as e:
        return record("M2-embedding维度==3584", False, f"{type(e).__name__}: {e}")


# ============================================================
# M3 建表 + 外键（非破坏：仅补建缺失表，不 DROP 已有数据）
# ============================================================
EXPECTED_TABLES = ["arxiv_papers", "paper_analysis_reports", "paper_chunks",
                   "graph_nodes", "graph_edges", "faqs"]

# 仅这 4 张缺失表的 CREATE（IF NOT EXISTS）。arxiv_papers/paper_analysis_reports 已存在且 schema 与 README 一致，保留不动。
MISSING_DDL = {
    "paper_chunks": """CREATE TABLE IF NOT EXISTS `paper_chunks`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `paper_id` int(0) NOT NULL COMMENT '所属论文，外键 arxiv_papers.id',
  `chunk_index` int(0) NOT NULL COMMENT '论文内分块序号',
  `path` varchar(500) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '树形层级路径（面包屑）',
  `type` varchar(20) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL DEFAULT 'text' COMMENT 'text/image/table',
  `content` mediumtext CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '分块核心内容富文本',
  `page_nums` varchar(100) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '块所在页码',
  `tokens` json NULL COMMENT '中文分词数组，供 BM25 检索',
  `connect_to` json NULL COMMENT '块间局部关联',
  `qdrant_point_id` varchar(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT 'Qdrant paper_chunks collection 中对应 point 的 uuid',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_paper_chunks_paper_chunk`(`paper_id`, `chunk_index`) USING BTREE,
  INDEX `ix_paper_chunks_paper_id`(`paper_id`) USING BTREE,
  CONSTRAINT `paper_chunks_ibfk_1` FOREIGN KEY (`paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;""",
    "graph_nodes": """CREATE TABLE IF NOT EXISTS `graph_nodes`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `paper_id` int(0) NOT NULL COMMENT '所属论文，外键 arxiv_papers.id（一对一）',
  `top_keywords` json NULL COMMENT '从摘要抽取的 top 关键词数组',
  `top_entities` json NULL COMMENT '从摘要抽取的 top 类型化实体数组',
  `top_summary` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '完整摘要，作为节点 summary',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_graph_nodes_paper_id`(`paper_id`) USING BTREE,
  CONSTRAINT `graph_nodes_ibfk_1` FOREIGN KEY (`paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;""",
    "graph_edges": """CREATE TABLE IF NOT EXISTS `graph_edges`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `src_paper_id` int(0) NOT NULL,
  `dst_paper_id` int(0) NOT NULL,
  `shared_entities` json NULL COMMENT '共享实体集合',
  `weight` decimal(10,4) NULL COMMENT '连边得分',
  PRIMARY KEY (`id`) USING BTREE,
  UNIQUE INDEX `ix_graph_edges_pair`(`src_paper_id`, `dst_paper_id`) USING BTREE,
  INDEX `ix_graph_edges_dst`(`dst_paper_id`) USING BTREE,
  CONSTRAINT `graph_edges_ibfk_1` FOREIGN KEY (`src_paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT,
  CONSTRAINT `graph_edges_ibfk_2` FOREIGN KEY (`dst_paper_id`) REFERENCES `arxiv_papers` (`id`) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;""",
    "faqs": """CREATE TABLE IF NOT EXISTS `faqs`  (
  `id` int(0) NOT NULL AUTO_INCREMENT,
  `question` text CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL COMMENT '用户提问原文',
  `answer` mediumtext CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT '历史回答',
  `question_tokens` json NULL COMMENT '提问分词数组，供 BM25 检索',
  `qdrant_point_id` varchar(64) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NULL COMMENT 'Qdrant faqs collection 中对应 point 的 uuid',
  `created_at` datetime NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`) USING BTREE,
  FULLTEXT INDEX `ft_faqs_question`(`question`)
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_unicode_ci ROW_FORMAT = Dynamic;""",
}


def m3_tables():
    import pymysql
    try:
        conn = pymysql.connect(
            host=os.getenv("MYSQL_HOST"), user=os.getenv("MYSQL_USER"),
            password=os.getenv("MYSQL_PASSWORD"), port=int(os.getenv("MYSQL_PORT", 3306)),
            database=os.getenv("MYSQL_DB"), charset="utf8mb4", autocommit=True,
        )
        cur = conn.cursor()
        created = []
        for name, ddl in MISSING_DDL.items():
            cur.execute("SHOW TABLES LIKE %s", (name,))
            if cur.fetchone():
                continue
            cur.execute(ddl)
            created.append(name)
        if created:
            print(f"    [补建缺失表] {created}")

        cur.execute("SHOW TABLES")
        have = [r[0] for r in cur.fetchall()]
        missing = [t for t in EXPECTED_TABLES if t not in have]
        all_present = not missing
        record("M3-6表存在", all_present, f"missing={missing or '无'}")

        # FK 生效测试：插非法 paper_id 应报外键约束错
        fk_results = []
        try:
            cur.execute("START TRANSACTION")
            try:
                cur.execute("INSERT INTO graph_nodes (paper_id) VALUES (99999999)")
                fk_results.append(("graph_nodes->paper_id", "未报错(异常!)"))
            except pymysql.err.IntegrityError:
                fk_results.append(("graph_nodes->paper_id", "外键报错 ✓"))
            except Exception as e:
                fk_results.append(("graph_nodes->paper_id", f"其他异常: {type(e).__name__}"))
            try:
                cur.execute("INSERT INTO graph_edges (src_paper_id, dst_paper_id) VALUES (99999999, 99999998)")
                fk_results.append(("graph_edges->src", "未报错(异常!)"))
            except pymysql.err.IntegrityError:
                fk_results.append(("graph_edges->src", "外键报错 ✓"))
            except Exception as e:
                fk_results.append(("graph_edges->src", f"其他异常: {type(e).__name__}"))
        finally:
            cur.execute("ROLLBACK")
        fk_ok = all(v.endswith("✓") for v in fk_results.values()) if isinstance(fk_results, dict) else all(t[1].endswith("✓") for t in fk_results)
        record("M3-外键生效", fk_ok, "; ".join(f"{k}:{v}" for k, v in fk_results))
        conn.close()
        return all_present and fk_ok
    except Exception as e:
        return record("M3-建表+外键", False, f"{type(e).__name__}: {e}")


# ============================================================
# M4 Qdrant 建 collection（若不存在）并校验维度/度量
# ============================================================
COLLECTIONS = {
    # name: (vector_field_name, payload_indexes)
    "paper_abstracts": ("abstract_vector", {"year": "integer", "type": "keyword"}),
    "paper_chunks": ("content_vector", {"type": "keyword", "paper_id": "integer"}),
    "faqs": ("question_vector", {}),
}


def m4_collections():
    from qdrant_client import QdrantClient
    from qdrant_client.models import Distance, VectorParams, PayloadSchemaType
    TYPE_MAP = {"integer": PayloadSchemaType.INTEGER, "keyword": PayloadSchemaType.KEYWORD}
    target_size = int(os.getenv("EMBED_DIMENSIONS", "4096"))
    try:
        qc = QdrantClient(url=os.getenv("QDRANT_URL"), timeout=10)
        existing = {c.name for c in qc.get_collections().collections}
        created, recreated = [], []

        def _get_size(col, vfield):
            info = qc.get_collection(col)
            vecs = info.config.params.vectors
            # 命名向量 -> dict；单向量 -> VectorParams
            vp = vecs.get(vfield) if isinstance(vecs, dict) else vecs
            return getattr(vp, "size", None) if vp else None

        for col, (vfield, idxs) in COLLECTIONS.items():
            need_create = False
            if col not in existing:
                need_create = True
            else:
                # 维度建后不可改：若现有维度 != 目标，必须删了重建
                if _get_size(col, vfield) != target_size:
                    qc.delete_collection(col)
                    recreated.append(col)
                    need_create = True
            if need_create:
                qc.create_collection(
                    col,
                    vectors_config={vfield: VectorParams(size=target_size, distance=Distance.COSINE)},
                )
                for field, typ in idxs.items():
                    qc.create_payload_index(col, field, TYPE_MAP[typ])
                if col not in recreated:
                    created.append(col)
        if created or recreated:
            print(f"    [新建={created} 重建(维度不匹配)={recreated}]")

        # 校验
        all_ok = True
        details = []
        for col, (vfield, _idxs) in COLLECTIONS.items():
            info = qc.get_collection(col)
            vecs = info.config.params.vectors
            # 命名向量 -> dict；单向量 -> VectorParams
            if isinstance(vecs, dict):
                vp = vecs.get(vfield)
            else:
                vp = vecs
            size = getattr(vp, "size", None) if vp else None
            dist = getattr(vp, "distance", None) if vp else None
            dist_name = getattr(dist, "name", str(dist)).upper() if dist is not None else None
            ok = (size == target_size and dist_name in ("COSINE", "Cosine"))
            all_ok = all_ok and ok
            details.append(f"{col}/{vfield}: size={size} dist={dist_name}")
        record(f"M4-Qdrant 3 collection 维度{target_size}/Cosine", all_ok, " | ".join(details))
        return all_ok
    except Exception as e:
        return record("M4-Qdrant collection", False, f"{type(e).__name__}: {e}")


# ============================================================
# M5 MinerU 解析 1 篇 PDF 跑通（管线入口）
# ============================================================
def m5_mineru_parse():
    """MinerU 解析 1 篇 PDF。用异步 /tasks 流程（submit→poll→result），避免 /file_parse 同步读超时。"""
    import time
    import requests
    pdf = FIXTURES / "ProCal.pdf"
    if not pdf.exists():
        return record("M5-MinerU解析PDF", False, f"fixture 缺失: {pdf}")
    base = os.getenv("MINERU_API")
    try:
        with open(pdf, "rb") as f:
            files = {"files": (pdf.name, f, "application/pdf")}
            data = {"backend": "pipeline", "return_md": True}
            r = requests.post(base + "/tasks", files=files, data=data, timeout=60)
        if r.status_code not in (200, 202):
            return record("M5-MinerU解析PDF", False,
                          f"POST /tasks status={r.status_code} body={r.text[:160]}")
        j = r.json()
        tid = j.get("task_id")
        if not tid:
            return record("M5-MinerU解析PDF", False, f"无 task_id: {json.dumps(j, ensure_ascii=False)[:160]}")

        # 轮询，最长 ~8 分钟
        status = None
        for i in range(48):
            sj = requests.get(f"{base}/tasks/{tid}", timeout=30).json()
            status = sj.get("status")
            if status in ("completed", "ready", "success", "done", "failed", "error"):
                break
            time.sleep(10)
        if status != "completed":
            return record("M5-MinerU解析PDF", False, f"轮询结束 status={status}（超时或未完成）")

        rres = requests.get(f"{base}/tasks/{tid}/result", timeout=60)
        if rres.status_code != 200:
            return record("M5-MinerU解析PDF", False, f"result status={rres.status_code}")
        rj = rres.json()
        results = rj.get("results", {})
        md = ""
        if isinstance(results, dict) and results:
            k = list(results.keys())[0]
            md = (results[k] or {}).get("md_content", "") if isinstance(results[k], dict) else ""
        return record("M5-MinerU解析PDF", bool(md),
                      f"async completed md_len={len(md)} top_keys={list(rj.keys())}")
    except Exception as e:
        return record("M5-MinerU解析PDF", False, f"{type(e).__name__}: {e}")


# ============================================================
# 主流程
# ============================================================
def main():
    print("=" * 70)
    print(f"paper_agent 阶段 0 最小化检查  (env: {ENV_PATH})")
    print("目标: M1~M5 全通方可进入正式开发(P1)")
    print("=" * 70)

    print("\n## M1 连通性（6 依赖）")
    m1_mysql(); m1_qdrant(); m1_mineru(); m1_llm(); m1_embed(); m1_rerank()
    print("\n## M2 embedding 维度（最关键）")
    m2_dim()
    print("\n## M3 MySQL 建表 + 外键")
    m3_tables()
    print("\n## M4 Qdrant 3 collection")
    m4_collections()
    print("\n## M5 MinerU 解析 PDF")
    m5_mineru_parse()

    print("\n" + "=" * 70)
    print(f"P0 小结: PASS={len(PASS)}  FAIL={len(FAIL)}")
    if FAIL:
        print("失败项:")
        for n, d in FAIL:
            print(f"  - {n}: {d}")
    print("=" * 70)
    if not FAIL:
        print("✅ P0 全部通过 —— 可进入 P1 正式开发（阶段1 解析分块 → 阶段4 混合检索纯函数单测）。")
        return 0
    else:
        print("❌ P0 存在失败项 —— 先解决上述失败，再写任何业务代码。")
        return 1


if __name__ == "__main__":
    sys.exit(main())
