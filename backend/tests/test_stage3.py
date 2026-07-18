# -*- coding: utf-8 -*-
"""阶段3 测试（TEST_PLAN T3.1~T3.5）：知识图谱构建（B3 语义化连边）。

- T3.1 节点一对一：每篇论文在 graph_nodes 恰好一条；paper_id 唯一索引生效
- T3.2 语义连边阈值边界：A-B（语义同源 weight≥COS_THRESHOLD）有边；A-D（语义不相近）无边；
      精确串交集为 0 也可连边（B3 修正 DINO 家族 Dice≈0.15 失真）；weight 与公式手算一致
- T3.3 实体向量缓存幂等：确定性 UUID5 point_id 按实体名去重；全命中复用不重复 embed
- T3.4 shared_entities 形状 + 缺实体/缺向量边界：top-3 语义对 {a,b,cos}；
      E 缺实体→weight 回退 paper_cos 单判连边；F 缺 abstract 向量→该对跳过 weight=0
- T3.5 级联删除：删论文 A → MySQL 级联；entity_vectors 不级联（按名全局共享，他篇复用）

确定性、无 API：实体/论文向量用 one-hot 合成向量 upsert 到 Qdrant（entity_vectors /
paper_abstracts），不调真实 embedding。所有测试实体名加 "TESTS3:" 前缀，隔离且不污染真实
case2 数据。B3 的「语义价值」（self-supervised ViT ≈ robust features）由 case2 真实 embedding
在阶段4/步骤2 验证，本文件只验算法与接线。

运行：
  cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_stage3.py -v -s
"""
import logging
from pathlib import Path
from typing import List

import pytest
import pymysql

from backend.ingest import graph, embed
from backend.db import mysql, qdrant
from backend.config import settings

DIM = settings.embed_dimensions          # 4096
ABSTRACT_FAMILY = DIM - 6                # A/B/C/E abstract → one-hot 此位（彼此 cos=1）
ABSTRACT_DISTANT = DIM - 5               # D abstract → one-hot 此位（与 family cos=0）

# ============================================================
# 夹具：实体（"TESTS3:" 前缀，隔离不污染真实数据；A/B/C 共享同实体名→cos=1.0）
# ============================================================
def _ent(names):
    return [{"name": n, "type": "x"} for n in names]

_ENT_A = _ent(["TESTS3:OVOD", "TESTS3:VLM", "TESTS3:CLIP", "TESTS3:COCO"])
_ENT_B = _ent(["TESTS3:OVOD", "TESTS3:VLM", "TESTS3:CLIP", "TESTS3:ViLD"])
_ENT_C = _ent(["TESTS3:OVOD", "TESTS3:VLM", "TESTS3:COCO", "TESTS3:ViLD"])
_ENT_D = _ent(["TESTS3:QuantumCircuit", "TESTS3:ErrorCorrection",
               "TESTS3:Qubit", "TESTS3:Superposition"])
_ENT_F = _ent(["TESTS3:OVOD", "TESTS3:VLM", "TESTS3:CLIP"])   # F 有实体但无 abstract 向量


def _onehot(seed: int):
    """合成单位向量：仅第 seed 位为 1.0。相同 seed→cos 1.0，不同 seed→cos 0.0。"""
    v = [0.0] * DIM
    if 0 <= seed < DIM:
        v[seed] = 1.0
    return v


def _all_entity_names():
    """收集所有测试实体名（A/B/C/D/F；E 无）→ 分配互异 one-hot 位（0,1,2,...）。"""
    names = []
    for ents in (_ENT_A, _ENT_B, _ENT_C, _ENT_D, _ENT_F):
        for e in ents:
            n = e["name"].lower()
            if n not in names:
                names.append(n)
    return names


_ENTITY_SEED = {n: i for i, n in enumerate(_all_entity_names())}   # name(lower) -> one-hot 位

# 隔离标识：所有测试 abstract point 的 payload 带此字段，清理按此扫删
# （实体点已用 tests3: 名前缀隔离）。扫删不依赖「记 id」，可清掉历史残留。
TEST_MARKER = "stage3"


def _sweep_test_abstract_points() -> int:
    """按 _test_marker 扫删 paper_abstracts 中所有测试点（含历史/崩溃残留）。"""
    qc = qdrant._client()
    ids: List[int] = []
    offset = None
    while True:
        pts, offset = qc.scroll("paper_abstracts", limit=500, offset=offset,
                                with_payload=True, with_vectors=False)
        ids.extend(p.id for p in pts
                   if (p.payload or {}).get("_test_marker") == TEST_MARKER)
        if not offset:
            break
    for i in range(0, len(ids), 500):
        qc.delete("paper_abstracts", points_selector=ids[i:i + 500])
    return len(ids)


def _sweep_test_entity_points() -> int:
    """按 tests3: 名前缀扫删 entity_vectors 中所有测试点（含历史残留）。"""
    qc = qdrant._client()
    ids: List[str] = []
    offset = None
    while True:
        pts, offset = qc.scroll("entity_vectors", limit=500, offset=offset,
                                with_payload=True, with_vectors=False)
        ids.extend(p.id for p in pts
                   if str((p.payload or {}).get("name", "")).startswith("tests3:"))
        if not offset:
            break
    for i in range(0, len(ids), 500):
        qc.delete("entity_vectors", points_selector=ids[i:i + 500])
    return len(ids)


def _cleanup(*paper_ids):
    """级联删除测试论文 + 按 marker 扫删 Qdrant 测试点（含历史/崩溃残留）。

    不吞异常：Qdrant 删除失败会记 warning（Qdrant delete 对不存在的 id 幂等不报错，
    此处只为暴露真实连接/配置问题）。扫删按 payload marker / name 前缀，与 id 无关，
    故 fixture 崩溃/中断遗留的点也能在下次跑测试时被清掉，不再污染真实 collection。
    """
    for pid in paper_ids:
        if pid is None:
            continue
        if mysql.get_paper(pid) is not None:
            mysql.delete_paper(pid)
    n_abs = _sweep_test_abstract_points()
    n_ent = _sweep_test_entity_points()
    logging.warning("_cleanup(stage3): 扫删测试点 paper_abstracts=%d entity_vectors=%d",
                    n_abs, n_ent)


@pytest.fixture
def world():
    """建 A/B/C/D/E/F 六篇论文 + graph_nodes；并 upsert 合成向量到 Qdrant：
    - 实体向量 → entity_vectors（one-hello，按名 UUID5 去重）；
    - 论文向量 → paper_abstracts（A/B/C/E=family, D=distant, F 不 upsert→缺向量）。
    返回 {"ids":{...}, "nodes":{pid:node}}。用例结束 _cleanup 按 _test_marker 扫删
    paper_abstracts + 按 tests3: 前缀扫删 entity_vectors（含历史残留，不依赖 id）。
    """
    titles = {k: f"TEST_Stage3_{k}" for k in "ABCDEF"}
    files = {k: f"TEST_Stage3_{k}.pdf" for k in "ABCDEF"}
    ents = {"A": _ENT_A, "B": _ENT_B, "C": _ENT_C, "D": _ENT_D, "E": [], "F": _ENT_F}
    abstract_seed = {"A": ABSTRACT_FAMILY, "B": ABSTRACT_FAMILY, "C": ABSTRACT_FAMILY,
                     "D": ABSTRACT_DISTANT, "E": ABSTRACT_FAMILY, "F": None}

    ids, nodes = {}, {}
    try:
        for k in "ABCDEF":
            rec = mysql.insert_paper(filename=files[k], title=titles[k],
                                     abstract=f"abstract of {k}")
            pid = rec["id"]
            ids[k] = pid
            mysql.upsert_graph_node(pid, top_keywords=[k, "kw"],
                                    top_entities=ents[k], top_summary=f"summary {k}")
            nodes[pid] = mysql.get_graph_node(pid)

        # A 落 1 chunk + 1 report，供 T3.5 级联删除验证
        mysql.insert_chunks([{
            "paper_id": ids["A"], "chunk_index": 0, "path": "# A", "type": "text",
            "content": "chunk content of A", "page_nums": "1",
            "tokens": ["chunk", "content"], "connect_to": [],
        }])
        mysql.upsert_report(ids["A"], {f: f"val_{f}" for f in mysql.REPORT_FIELDS})

        # —— upsert 合成向量到 Qdrant（无 API）——
        for n in _all_entity_names():
            qdrant.upsert_entity_point(n, _onehot(_ENTITY_SEED[n]))
        for k, pid in ids.items():
            seed = abstract_seed[k]
            if seed is None:        # F：不 upsert abstract 向量（缺向量边界）
                continue
            qdrant.upsert_abstract_point(pid, _onehot(seed),
                                          payload={"paper_id": pid,
                                                   "abstract": f"abstract of {k}",
                                                   "_test_marker": TEST_MARKER})

        yield {"ids": ids, "nodes": nodes}
    finally:
        _cleanup(*ids.values())


def _edge_between(edges, pid_x, pid_y):
    lo, hi = sorted((pid_x, pid_y))
    for e in edges:
        if e["src_paper_id"] == lo and e["dst_paper_id"] == hi:
            return e
    return None


# ============================================================
# T3.1 节点一对一
# ============================================================
def test_t3_1_node_one_to_one(world):
    pid = world["ids"]["A"]

    assert mysql.count_graph_nodes(pid) == 1

    mysql.upsert_graph_node(pid, top_keywords=["updated", "kw2"],
                            top_entities=[{"name": "NEW", "type": "x"}],
                            top_summary="updated summary")
    assert mysql.count_graph_nodes(pid) == 1
    node = mysql.get_graph_node(pid)
    assert node["top_keywords"] == ["updated", "kw2"]
    assert node["top_summary"] == "updated summary"

    with pytest.raises(pymysql.err.IntegrityError):
        with mysql._conn() as c:
            with c.cursor() as cur:
                cur.execute(
                    "INSERT INTO graph_nodes (paper_id, top_keywords, top_entities, top_summary) "
                    "VALUES (%s,%s,%s,%s)", (pid, '["dup"]', '["dup"]', "dup"))
                c.commit()


# ============================================================
# T3.2 语义连边阈值边界（B3 核心）
# ============================================================
def test_t3_2_semantic_edge_boundary(world):
    ids, nodes = world["ids"], world["nodes"]
    A, B, C, D = ids["A"], ids["B"], ids["C"], ids["D"]

    # —— A-B：语义同源（同 abstract family + 共享实体名 cos=1.0）→ weight 高 → 连边 ——
    ov_ab = graph.pair_overlap(nodes[A], nodes[B])
    assert ov_ab["mode"] == "semantic"
    assert ov_ab["paper_cos"] == pytest.approx(1.0)        # 同 family one-hot
    assert ov_ab["entity_cos"] == pytest.approx(1.0)       # 共享 OVOD/VLM/CLIP cos=1.0 → top3 均 1.0
    assert ov_ab["weight"] == pytest.approx(1.0)
    assert ov_ab["weight"] >= graph.COS_THRESHOLD
    # shared_entities 形状：list[{a,b,cos}]，最高对应同名实体
    assert len(ov_ab["shared_entities"]) == graph.TOP_K_ENTITY
    first = ov_ab["shared_entities"][0]
    assert set(first.keys()) == {"a", "b", "cos"}
    assert first["cos"] == pytest.approx(1.0)
    assert first["a"] == first["b"]                       # 同名实体对

    # —— A-D：语义不相近（abstract family vs distant cos=0；实体量子无共享 cos=0）→ 无边 ——
    ov_ad = graph.pair_overlap(nodes[A], nodes[D])
    assert ov_ad["paper_cos"] == pytest.approx(0.0)
    assert ov_ad["entity_cos"] == pytest.approx(0.0)      # 全部 cross one-hot 正交
    assert ov_ad["weight"] < graph.COS_THRESHOLD
    assert graph.evaluate_pair(nodes[A], nodes[D]) is None

    # —— 建图（仅 A/B/C/D，隔离） ——
    n = graph.build_edges(paper_ids=[A, B, C, D])
    assert n == 3, f"期望 3 条边(A-B/A-C/B-C)，实际 {n}"

    ab = _edge_between(mysql.get_edges_of(A), A, B)
    assert ab is not None, "A-B 应有边"
    assert ab["weight"] == pytest.approx(ov_ab["weight"], abs=1e-4)
    # graph_edges.shared_entities 为 top-3 语义对（非旧精确串 list[str]）
    assert isinstance(ab["shared_entities"], list)
    assert set(ab["shared_entities"][0].keys()) == {"a", "b", "cos"}

    assert _edge_between(mysql.get_edges_of(A), A, C) is not None
    assert _edge_between(mysql.get_edges_of(B), B, C) is not None
    assert _edge_between(mysql.get_edges_of(A), A, D) is None, "A-D 不应连边"
    assert mysql.get_edges_of(D) == [], "D(无关论文) 不应有任何边"


# ============================================================
# T3.3 实体向量缓存幂等（entity_vectors，确定性 UUID5）
# ============================================================
def test_t3_3_entity_vector_cache_idempotent(world, monkeypatch):
    ids, nodes = world["ids"], world["nodes"]
    A, B = ids["A"], ids["B"]

    # fixture 已 upsert 全部实体向量 → build_edges 预热应全命中、不调 embed
    def _must_not_embed(names):
        raise AssertionError(f"不应 embed（应全命中缓存）: {names}")
    monkeypatch.setattr(embed, "embed_entities", _must_not_embed)

    n1 = graph.build_edges(paper_ids=[A, B])
    assert n1 == 1
    n2 = graph.build_edges(paper_ids=[A, B])   # 二次重建：仍不 embed、幂等
    assert n2 == 1

    # 确定性 UUID5：同名实体在 entity_vectors 恰好一个 point（跨 A/B 共享）
    shared_name = "tests3:ovod"
    ev = qdrant.get_entity_vectors([shared_name])
    assert shared_name in ev, "OVOD 实体向量应可按名取回"
    # 取回的仍是 fixture upsert 的 one-hot（未被覆盖/重复 embed 改动）
    vec = ev[shared_name]
    assert vec[_ENTITY_SEED[shared_name]] == pytest.approx(1.0)
    assert sum(v for v in vec) == pytest.approx(1.0)       # 单位向量（one-hot）

    # A/B 共享同一 OVOD point（UUID5 一致）
    assert qdrant.entity_point_id("OVOD") == qdrant.entity_point_id("OVOD")
    monkeypatch.undo()


# ============================================================
# T3.4 shared_entities 形状 + 缺实体/缺向量边界
# ============================================================
def test_t3_4_shared_shape_and_missing_boundaries(world):
    ids, nodes = world["ids"], world["nodes"]
    A, B, E, F = ids["A"], ids["B"], ids["E"], ids["F"]

    # E 缺实体 → entity_cos=None → weight 回退 paper_cos（A、E 同 family abstract→paper_cos=1.0）
    assert not nodes[E]["top_entities"], "E 应缺 top_entities"
    ov_ae = graph.pair_overlap(nodes[A], nodes[E])
    assert ov_ae["entity_cos"] is None
    assert ov_ae["paper_cos"] == pytest.approx(1.0)
    assert ov_ae["weight"] == pytest.approx(1.0)          # 回退 paper_cos
    assert ov_ae["shared_entities"] == []
    assert graph.evaluate_pair(nodes[A], nodes[E]) is not None, "缺实体应单凭 paper_cos 连边"

    # F 缺 abstract 向量 → paper_cos=None → A1 回退 entity_cos（F 实体=OVOD/VLM/CLIP 是 A 子集，
    # entity_cos=1.0）→ weight 回退 1.0 → 仍连边（修正旧 bug：缺向量不该判 weight=0 孤立）。
    # 注：paper_cos=None 不卡 B2 floor 门（防缺向量孤立），故 evaluate_pair 仍连。
    assert nodes[F]["top_entities"], "F 应有实体"
    ov_af = graph.pair_overlap(nodes[A], nodes[F])
    assert ov_af["paper_cos"] is None
    assert ov_af["entity_cos"] == pytest.approx(1.0)
    assert ov_af["weight"] == pytest.approx(1.0)          # A1 回退 entity_cos
    assert graph.evaluate_pair(nodes[A], nodes[F]) is not None, "F 缺 abstract 但实体强相关应连边"

    # shared_entities 为 top-3 语义对，每项 {a,b,cos}
    ov_ab = graph.pair_overlap(nodes[A], nodes[B])
    for p in ov_ab["shared_entities"]:
        assert set(p.keys()) == {"a", "b", "cos"}


# ============================================================
# T3.5 级联删除（含 entity_vectors 全局性）
# ============================================================
def test_t3_5_cascade_delete(world):
    ids, nodes = world["ids"], world["nodes"]
    A, B, C = ids["A"], ids["B"], ids["C"]

    graph.build_edges(paper_ids=[A, B, C])
    assert _edge_between(mysql.get_edges_of(A), A, B) is not None
    assert _edge_between(mysql.get_edges_of(B), B, C) is not None

    # 共享实体名（A/B/C 都用 OVOD），删 A 前 entity_vectors 有该 point
    shared_name = "tests3:ovod"
    assert shared_name in qdrant.get_entity_vectors([shared_name])

    mysql.delete_paper(A)

    # MySQL 级联：arxiv_papers / graph_nodes / graph_edges(A) / chunks / report 中 A 消失
    assert mysql.get_paper(A) is None
    assert mysql.get_graph_node(A) is None
    assert mysql.get_edges_of(A) == []
    assert mysql.get_chunks(A) == []
    assert mysql.get_report(A) is None

    # 不含 A 的边（B-C）不受影响
    assert _edge_between(mysql.get_edges_of(B), B, C) is not None
    assert mysql.get_paper(B) is not None and mysql.get_graph_node(B) is not None

    # entity_vectors 不级联：A 虽删，OVOD 向量仍存（B/C 复用同一实体名 point）
    assert shared_name in qdrant.get_entity_vectors([shared_name]), \
        "entity_vectors 按名全局共享，删论文不应删实体向量"
