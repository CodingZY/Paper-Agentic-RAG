# -*- coding: utf-8 -*-
"""MySQL 数据层：6 表的轻量 CRUD（pymysql 直连，不引入 ORM 依赖）。

设计要点：
- 表结构以 research_agent_db.sql 为准（arxiv_papers / paper_analysis_reports /
  paper_chunks / graph_nodes / graph_edges / faqs）。
- 去重：arxiv_papers.filename 有唯一索引 ix_arxiv_papers_url；按 filename 判定是否已入库。
- paper_chunks：(paper_id, chunk_index) 唯一，chunk_index 在同一篇内连续从 0 起。
- 所有 JSON 字段（tokens / connect_to / ...）以 JSON 字符串写入，读取时由调用方解析。
"""
import json
from typing import Optional, List, Dict, Any, Iterable, Tuple
import pymysql
from ..config import settings


def _conn():
    return pymysql.connect(
        host=settings.mysql_host, port=settings.mysql_port,
        user=settings.mysql_user, password=settings.mysql_password,
        database=settings.mysql_db, charset="utf8mb4",
        autocommit=False,
    )


# ============================================================
# arxiv_papers
# ============================================================
def get_paper_by_filename(filename: str) -> Optional[Dict[str, Any]]:
    """按 filename 查论文，返回 dict（含 id）或 None。"""
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT * FROM arxiv_papers WHERE filename=%s", (filename,))
            return cur.fetchone()


def get_paper(paper_id: int) -> Optional[Dict[str, Any]]:
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT * FROM arxiv_papers WHERE id=%s", (paper_id,))
            return cur.fetchone()


def insert_paper(
    filename: str,
    title: str,
    abstract: Optional[str] = None,
    authors: Optional[Any] = None,
    date: Optional[str] = None,
    pdf_url: Optional[str] = None,
) -> Dict[str, Any]:
    """插入论文元数据。authors 可为 list/None，内部序列化为 JSON。

    去重：若 filename 已存在，直接返回已有记录（命中 ix_arxiv_papers_url 唯一约束）。
    返回 {"id":..., "created":bool}。
    """
    existing = get_paper_by_filename(filename)
    if existing:
        return {"id": existing["id"], "created": False, "paper": existing}

    if authors is None:
        authors_json = None
    elif isinstance(authors, str):
        authors_json = authors
    else:
        authors_json = json.dumps(authors, ensure_ascii=False)

    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "INSERT INTO arxiv_papers (filename, title, abstract, authors, date, pdf_url) "
                "VALUES (%s,%s,%s,%s,%s,%s)",
                (filename, title, abstract, authors_json, date, pdf_url),
            )
            c.commit()
            return {"id": cur.lastrowid, "created": True}


def delete_paper(paper_id: int) -> int:
    """删除论文，依赖 ON DELETE CASCADE 级联清理 chunks/reports/graph。返回受影响行数。"""
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("DELETE FROM arxiv_papers WHERE id=%s", (paper_id,))
            n = cur.rowcount
            c.commit()
            return n


def list_papers() -> List[Dict[str, Any]]:
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT * FROM arxiv_papers ORDER BY id")
            return cur.fetchall()


def list_papers_stats() -> List[Dict[str, Any]]:
    """一条 SQL 取论文列表 + chunks 数 + 报告/图节点存在性（避免列表页 N+1 查询）。

    返回行含原 arxiv_papers 字段 + chunks(int) / has_report(0|1) / has_node(0|1)。
    """
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT p.*, "
                "(SELECT COUNT(*) FROM paper_chunks WHERE paper_id=p.id) AS chunks, "
                "EXISTS(SELECT 1 FROM paper_analysis_reports WHERE paper_id=p.id) AS has_report, "
                "EXISTS(SELECT 1 FROM graph_nodes WHERE paper_id=p.id) AS has_node "
                "FROM arxiv_papers p ORDER BY p.id DESC"
            )
            return cur.fetchall()


def list_complete_paper_ids() -> List[int]:
    """一条 SQL 取「已完整入库」(有 chunks + 报告 + 图节点) 的 paper_id 列表。

    供 scan 批量判 imported（避免 N+1：每篇单独 _is_complete 查 4 表）。
    注：_is_complete 还查 qdrant abstract_point，那部分由调用方批量补判
    （qdrant.get_abstract_vectors 批量），本函数只覆盖 MySQL 三项。
    """
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "SELECT p.id FROM arxiv_papers p "
                "WHERE EXISTS(SELECT 1 FROM paper_chunks WHERE paper_id=p.id) "
                "AND EXISTS(SELECT 1 FROM paper_analysis_reports WHERE paper_id=p.id) "
                "AND EXISTS(SELECT 1 FROM graph_nodes WHERE paper_id=p.id)"
            )
            return [row[0] for row in cur.fetchall()]


def get_filenames_by_ids(paper_ids: Iterable[int]) -> Dict[str, int]:
    """按 paper_id 集合查 {filename: paper_id}（供 scan 把完整入库的 paper_id 映射成 filename 集合）。"""
    ids = [int(i) for i in paper_ids if i is not None]
    if not ids:
        return {}
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "SELECT id, filename FROM arxiv_papers WHERE id IN (%s)"
                % ",".join(["%s"] * len(ids)),
                tuple(ids),
            )
            return {row[1]: row[0] for row in cur.fetchall() if row[1]}


# ============================================================
# paper_chunks
# ============================================================
def delete_chunks_of(paper_id: int) -> int:
    """删除某篇所有 chunk（重新入库前清理，保证 chunk_index 从 0 重新连续）。"""
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("DELETE FROM paper_chunks WHERE paper_id=%s", (paper_id,))
            n = cur.rowcount
            c.commit()
            return n


def insert_chunks(rows: Iterable[Dict[str, Any]]) -> int:
    """批量插入 paper_chunks。

    每个 row 需含：paper_id, chunk_index, path, type, content, page_nums, tokens, connect_to。
    tokens/connect_to 为 list 或 None，内部序列化为 JSON 字符串。
    qdrant_point_id 此阶段留空（阶段2 向量化后回填）。
    返回插入行数。
    """
    rows = list(rows)
    if not rows:
        return 0
    payload = []
    for r in rows:
        payload.append((
            r["paper_id"], r["chunk_index"], r.get("path"), r.get("type"),
            r.get("content"), r.get("page_nums"),
            _as_json(r.get("tokens")), _as_json(r.get("connect_to")),
            None,  # qdrant_point_id 阶段2 回填
        ))
    with _conn() as c:
        with c.cursor() as cur:
            cur.executemany(
                "INSERT INTO paper_chunks "
                "(paper_id, chunk_index, path, type, content, page_nums, tokens, connect_to, qdrant_point_id) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                payload,
            )
            c.commit()
            return cur.rowcount


def get_chunks(paper_id: int) -> List[Dict[str, Any]]:
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT id, paper_id, chunk_index, path, type, content, page_nums, "
                "tokens, connect_to, qdrant_point_id "
                "FROM paper_chunks WHERE paper_id=%s ORDER BY chunk_index",
                (paper_id,),
            )
            rows = list(cur.fetchall())
    for r in rows:
        r["tokens"] = _from_json(r.get("tokens"))
        r["connect_to"] = _from_json(r.get("connect_to"))
    return rows


def update_qdrant_point_id(chunk_pk_id: int, qdrant_point_id: str):
    """回填单个 paper_chunks.qdrant_point_id（按主键 id）。"""
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("UPDATE paper_chunks SET qdrant_point_id=%s WHERE id=%s",
                        (qdrant_point_id, chunk_pk_id))
            c.commit()


# ============================================================
# paper_analysis_reports（deepseek_report 七字段，paper_id 唯一）
# ============================================================
REPORT_FIELDS = ["research_question", "solved_problem", "core_method",
                 "datasets_used", "limitations", "experimental_results", "key_conclusions"]


def get_report(paper_id: int) -> Optional[Dict[str, Any]]:
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT * FROM paper_analysis_reports WHERE paper_id=%s", (paper_id,))
            return cur.fetchone()


def upsert_report(paper_id: int, report: Dict[str, Any]) -> bool:
    """幂等写七字段报告（paper_id 唯一）。已存在则 UPDATE，否则 INSERT。返回是否写入。"""
    cols = REPORT_FIELDS
    vals = [report.get(f) for f in cols]
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("SELECT id FROM paper_analysis_reports WHERE paper_id=%s", (paper_id,))
            if cur.fetchone():
                set_clause = ", ".join(f"{f}=%s" for f in cols)
                cur.execute(f"UPDATE paper_analysis_reports SET {set_clause} WHERE paper_id=%s",
                            (*vals, paper_id))
            else:
                cur.execute(
                    f"INSERT INTO paper_analysis_reports (paper_id, {', '.join(cols)}) "
                    f"VALUES (%s, {', '.join(['%s']*len(cols))})",
                    (paper_id, *vals),
                )
            c.commit()
            return True


def delete_report(paper_id: int):
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("DELETE FROM paper_analysis_reports WHERE paper_id=%s", (paper_id,))
            c.commit()


# ============================================================
# graph_nodes（论文级节点，paper_id 唯一）
# ============================================================
def get_graph_node(paper_id: int) -> Optional[Dict[str, Any]]:
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT * FROM graph_nodes WHERE paper_id=%s", (paper_id,))
            row = cur.fetchone()
    if row:
        row["top_keywords"] = _from_json(row.get("top_keywords"))
        row["top_entities"] = _from_json(row.get("top_entities"))
    return row


def upsert_graph_node(paper_id: int, top_keywords: Any, top_entities: Any,
                      top_summary: str) -> bool:
    """幂等写 graph_nodes（paper_id 唯一）。已存在则 UPDATE。"""
    kw = _as_json(top_keywords)
    ent = _as_json(top_entities)
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("SELECT id FROM graph_nodes WHERE paper_id=%s", (paper_id,))
            if cur.fetchone():
                cur.execute(
                    "UPDATE graph_nodes SET top_keywords=%s, top_entities=%s, top_summary=%s "
                    "WHERE paper_id=%s", (kw, ent, top_summary, paper_id))
            else:
                cur.execute(
                    "INSERT INTO graph_nodes (paper_id, top_keywords, top_entities, top_summary) "
                    "VALUES (%s,%s,%s,%s)", (paper_id, kw, ent, top_summary))
            c.commit()
            return True


def delete_graph_node(paper_id: int):
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("DELETE FROM graph_nodes WHERE paper_id=%s", (paper_id,))
            c.commit()


# ============================================================
# graph_nodes：批量查询
# ============================================================
def list_graph_nodes() -> List[Dict[str, Any]]:
    """返回全部 graph_nodes（top_keywords/top_entities 解析为 list）。按 paper_id 升序。"""
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT * FROM graph_nodes ORDER BY paper_id")
            rows = list(cur.fetchall())
    for r in rows:
        r["top_keywords"] = _from_json(r.get("top_keywords"))
        r["top_entities"] = _from_json(r.get("top_entities"))
    return rows


def get_graph_nodes(paper_ids: Iterable[int]) -> List[Dict[str, Any]]:
    """按 paper_id 列表批量取节点（top_keywords/top_entities 解析为 list）。"""
    ids = [p for p in paper_ids if p is not None]
    if not ids:
        return []
    ph = ",".join(["%s"] * len(ids))
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(f"SELECT * FROM graph_nodes WHERE paper_id IN ({ph}) ORDER BY paper_id",
                        tuple(ids))
            rows = list(cur.fetchall())
    for r in rows:
        r["top_keywords"] = _from_json(r.get("top_keywords"))
        r["top_entities"] = _from_json(r.get("top_entities"))
    return rows


def count_graph_nodes(paper_id: int) -> int:
    """数某篇论文在 graph_nodes 的行数（一对一约束下应恒为 0 或 1）。"""
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM graph_nodes WHERE paper_id=%s", (paper_id,))
            return cur.fetchone()[0]


# ============================================================
# graph_edges（跨文档论文间关联，src<dst 规范化，paper_id 唯一约束）
# ============================================================
def _norm_pair(a: int, b: int) -> Tuple[int, int]:
    """规范化 (src, dst)：src<dst，保证 ix_graph_edges_pair 唯一约束语义稳定。"""
    return (a, b) if a <= b else (b, a)


def upsert_graph_edge(paper_id_a: int, paper_id_b: int,
                      shared_entities: Any, weight: float) -> Dict[str, Any]:
    """幂等写一条边。命中 (src,dst) 唯一约束则 UPDATE，否则 INSERT。
    shared_entities 为 list/set/None → JSON 字符串；weight 为 float(存 decimal(10,4))。
    返回 {"id":..., "created":bool}；src==dst（自环）直接跳过。"""
    src, dst = _norm_pair(paper_id_a, paper_id_b)
    if src == dst:
        return {"id": None, "created": False}
    shared_json = _as_json(list(shared_entities) if shared_entities else None)
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "SELECT id FROM graph_edges WHERE src_paper_id=%s AND dst_paper_id=%s",
                (src, dst))
            row = cur.fetchone()
            if row:
                cur.execute(
                    "UPDATE graph_edges SET shared_entities=%s, weight=%s WHERE id=%s",
                    (shared_json, weight, row[0]))
                eid, created = row[0], False
            else:
                cur.execute(
                    "INSERT INTO graph_edges (src_paper_id, dst_paper_id, shared_entities, weight) "
                    "VALUES (%s,%s,%s,%s)", (src, dst, shared_json, weight))
                eid, created = cur.lastrowid, True
            c.commit()
            return {"id": eid, "created": created}


def get_edges_of(paper_id: int) -> List[Dict[str, Any]]:
    """取与某论文相关的所有边（src 或 dst 任一为该论文）。shared_entities 解析、weight→float。"""
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT * FROM graph_edges WHERE src_paper_id=%s OR dst_paper_id=%s "
                "ORDER BY weight DESC", (paper_id, paper_id))
            rows = list(cur.fetchall())
    for r in rows:
        r["shared_entities"] = _from_json(r.get("shared_entities"))
        r["weight"] = float(r["weight"]) if r.get("weight") is not None else None
    return rows


def get_all_edges() -> List[Dict[str, Any]]:
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT * FROM graph_edges ORDER BY src_paper_id, dst_paper_id")
            rows = list(cur.fetchall())
    for r in rows:
        r["shared_entities"] = _from_json(r.get("shared_entities"))
        r["weight"] = float(r["weight"]) if r.get("weight") is not None else None
    return rows


def delete_edges_of(paper_id: int) -> int:
    """删除与某论文相关的所有边（重建图谱前清理，保证幂等）。依赖 ON DELETE CASCADE 也会在删论文时触发。"""
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "DELETE FROM graph_edges WHERE src_paper_id=%s OR dst_paper_id=%s",
                (paper_id, paper_id))
            n = cur.rowcount
            c.commit()
            return n


# ============================================================
# faqs（用户问答历史；向量另存 Qdrant faqs collection）
# ============================================================
def insert_faq(question: str, answer: Optional[str] = None,
               question_tokens: Optional[Any] = None,
               qdrant_point_id: Optional[str] = None) -> Dict[str, Any]:
    """插入一条 FAQ，返回 {"id","created"}。不按 question 去重（不同问法各自落库，向量检索去重）。"""
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "INSERT INTO faqs (question, answer, question_tokens, qdrant_point_id) "
                "VALUES (%s,%s,%s,%s)",
                (question, answer, _as_json(question_tokens), qdrant_point_id))
            faq_id = cur.lastrowid
            c.commit()
            return {"id": faq_id, "created": True}


def update_faq_answer(faq_id: int, answer: str, qdrant_point_id: Optional[str] = None) -> bool:
    """回填 FAQ 答案 + qdrant_point_id（agent 跑完后回写历史）。"""
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute(
                "UPDATE faqs SET answer=%s, qdrant_point_id=%s WHERE id=%s",
                (answer, qdrant_point_id, faq_id))
            c.commit()
            return cur.rowcount > 0


def get_faq(faq_id: int) -> Optional[Dict[str, Any]]:
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT * FROM faqs WHERE id=%s", (faq_id,))
            row = cur.fetchone()
    if row:
        row["question_tokens"] = _from_json(row.get("question_tokens"))
    return row


def list_faqs() -> List[Dict[str, Any]]:
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute("SELECT * FROM faqs ORDER BY id")
            rows = list(cur.fetchall())
    for r in rows:
        r["question_tokens"] = _from_json(r.get("question_tokens"))
    return rows


def delete_faq(faq_id: int) -> int:
    """删一条 FAQ（测试清理用）。"""
    with _conn() as c:
        with c.cursor() as cur:
            cur.execute("DELETE FROM faqs WHERE id=%s", (faq_id,))
            n = cur.rowcount
            c.commit()
            return n


def search_faqs_fulltext(question: str, limit: int = 10) -> List[Dict[str, Any]]:
    """MySQL FULLTEXT（ft_faqs_question）召回候选 FAQ（lexical 路），供 RRF 融合。"""
    with _conn() as c:
        with c.cursor(pymysql.cursors.DictCursor) as cur:
            cur.execute(
                "SELECT *, MATCH(question) AGAINST(%s IN NATURAL LANGUAGE MODE) AS score "
                "FROM faqs WHERE MATCH(question) AGAINST(%s IN NATURAL LANGUAGE MODE) "
                "ORDER BY score DESC LIMIT %s", (question, question, limit))
            rows = list(cur.fetchall())
    for r in rows:
        r["question_tokens"] = _from_json(r.get("question_tokens"))
        r["score"] = float(r["score"]) if r.get("score") is not None else 0.0
    return rows


# ============================================================
# 工具
# ============================================================
def _as_json(v):
    if v is None:
        return None
    if isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False)


def _from_json(v):
    if not v:
        return None
    if isinstance(v, (list, dict)):
        return v
    try:
        return json.loads(v)
    except Exception:
        return v
