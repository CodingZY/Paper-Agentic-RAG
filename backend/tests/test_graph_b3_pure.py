# -*- coding: utf-8 -*-
"""B3 语义连边 —— 纯函数单测（不依赖 Qdrant / embedding API）。

覆盖 graph.py 的纯算法核心：
- _cosine：余弦
- _entity_pair_scores：跨论文实体对全矩阵 cos（按 cos 降序）
- _aggregate_entity：top-k 均值聚合 + 返回 top-k 对（k=3）
- _combine_weight：weight = α·paper_cos + (1-α)·entity_cos；entity_cos 缺失→回退 paper_cos
- score_pair：B3 主逻辑（组装上述，产出 weight + shared_entities top3 对）

语义正确性（"self-supervised ViT" ≈ "robust features w/o supervision"）由真实 embedding 在
case2（TEST_PLAN T4.0/步骤2）验证；本文件只验证算法与接线正确性，故用合成小向量、确定性、无 API。

运行：
  cd backend/tests && PYTHONUTF8=1 D:/Anaconda3/envs/agent_env/python.exe -m pytest test_graph_b3_pure.py -v -s
"""
import math

import pytest

from backend.ingest import graph


# ============================================================
# _cosine
# ============================================================
def test_cosine_identical_is_one():
    assert graph._cosine([1.0, 0.0, 0.0], [1.0, 0.0, 0.0]) == pytest.approx(1.0)


def test_cosine_orthogonal_is_zero():
    assert graph._cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)


def test_cosine_45deg():
    # [1,0] vs [1,1] -> 1/sqrt(2)
    assert graph._cosine([1.0, 0.0], [1.0, 1.0]) == pytest.approx(1 / math.sqrt(2), abs=1e-6)


def test_cosine_zero_vector_safe_zero():
    # 零向量分母为 0 → 返回 0.0（不抛错）
    assert graph._cosine([0.0, 0.0], [1.0, 0.0]) == 0.0
    assert graph._cosine([0.0, 0.0], [0.0, 0.0]) == 0.0


# ============================================================
# _entity_pair_scores：跨论文实体对全矩阵，按 cos 降序
# ============================================================
def test_entity_pair_scores_all_combos_sorted_desc():
    names_a = ["x", "y"]
    vecs_a = [[1.0, 0.0], [0.0, 1.0]]
    names_b = ["x", "z"]
    vecs_b = [[1.0, 0.0], [1.0, 1.0]]
    scores = graph._entity_pair_scores(names_a, vecs_a, names_b, vecs_b)
    # 4 对：(x,x)=1.0, (x,z)=1/sqrt2, (y,x)=0, (y,z)=1/sqrt2
    assert len(scores) == 4
    assert [s["cos"] for s in scores] == sorted([s["cos"] for s in scores], reverse=True)
    # 最高对是 (x,x) cos=1.0
    top = scores[0]
    assert {top["a"], top["b"]} == {"x", "x"}
    assert top["cos"] == pytest.approx(1.0)


def test_entity_pair_scores_empty_when_no_vectors():
    # 一侧无向量 → 无对
    assert graph._entity_pair_scores([], [], ["x"], [[1.0, 0.0]]) == []
    assert graph._entity_pair_scores(["x"], [[1.0, 0.0]], [], []) == []


# ============================================================
# _aggregate_entity：top-k 均值 + 返回 top-k 对
# ============================================================
def test_aggregate_top3_mean():
    pairs = [{"a": "a1", "b": "b1", "cos": 0.9},
             {"a": "a2", "b": "b2", "cos": 0.8},
             {"a": "a3", "b": "b3", "cos": 0.7},
             {"a": "a4", "b": "b4", "cos": 0.2}]
    score, top = graph._aggregate_entity(pairs, k=3)
    assert score == pytest.approx((0.9 + 0.8 + 0.7) / 3)
    assert len(top) == 3
    assert [t["cos"] for t in top] == [0.9, 0.8, 0.7]   # 降序


def test_aggregate_fewer_than_k_uses_all():
    pairs = [{"a": "a1", "b": "b1", "cos": 0.6},
             {"a": "a2", "b": "b2", "cos": 0.4}]
    score, top = graph._aggregate_entity(pairs, k=3)
    assert score == pytest.approx((0.6 + 0.4) / 2)
    assert len(top) == 2


def test_aggregate_empty():
    score, top = graph._aggregate_entity([], k=3)
    assert score == 0.0
    assert top == []


# ============================================================
# _combine_weight：α·paper + (1-α)·entity；entity 缺失→回退 paper；paper 缺失→回退 entity
# （v2.1 A1 修正：paper_cos=None 不再归 0，对称回退 entity_cos。
#   旧 bug：493 缺 abstract 向量 → paper_cos=None → 即使 entity_cos=1.0 也 weight=0 → 孤立）
# ============================================================
def test_combine_weight_blend():
    assert graph._combine_weight(0.9, 0.8, alpha=0.5) == pytest.approx(0.85)


def test_combine_weight_entity_missing_falls_back_to_paper():
    # 缺实体 → entity_cos=None → weight=paper_cos（"单凭论文级"）
    assert graph._combine_weight(0.9, None, alpha=0.5) == pytest.approx(0.9)
    # α 不影响回退路径
    assert graph._combine_weight(0.9, None, alpha=0.1) == pytest.approx(0.9)


def test_combine_weight_paper_missing_falls_back_to_entity():
    # A1：缺 abstract 向量 → paper_cos=None → 回退 entity_cos（对称于 entity→paper 回退）
    assert graph._combine_weight(None, 0.8, alpha=0.5) == pytest.approx(0.8)
    assert graph._combine_weight(None, 0.8, alpha=0.1) == pytest.approx(0.8)
    # α 不影响回退路径


def test_combine_weight_both_missing_is_zero():
    # 两侧都缺 → 无任何信号 → 0（该对跳过）
    assert graph._combine_weight(None, None, alpha=0.5) == 0.0


# ============================================================
# score_pair：B3 主逻辑
# ============================================================
def test_score_pair_both_have_entities():
    ents_a = [("self-supervised ViT", [1.0, 0.0]), ("CLIP", [0.0, 1.0])]
    ents_b = [("robust visual features", [1.0, 1.0]), ("CLIP", [0.0, 1.0])]
    # 对：(self..ViT, robust..)=1/sqrt2≈0.707, (self..ViT, CLIP)=0, (CLIP, robust..)=1/sqrt2, (CLIP,CLIP)=1.0
    # top3 = [1.0, 0.707, 0.707] → mean ≈ 0.8047
    paper_cos = 0.9
    res = graph.score_pair(ents_a, ents_b, paper_cos, alpha=0.5)
    expected_entity = (1.0 + 1 / math.sqrt(2) + 1 / math.sqrt(2)) / 3
    assert res["entity_cos"] == pytest.approx(expected_entity, abs=1e-4)
    assert res["paper_cos"] == pytest.approx(0.9)
    assert res["weight"] == pytest.approx(0.5 * 0.9 + 0.5 * expected_entity, abs=1e-4)
    assert len(res["shared_entities"]) == 3
    # shared_entities 形状：每项 {a,b,cos}
    first = res["shared_entities"][0]
    assert set(first.keys()) == {"a", "b", "cos"}
    assert first["cos"] == pytest.approx(1.0)
    # 最高对应 CLIP↔CLIP
    assert {first["a"], first["b"]} == {"CLIP", "CLIP"}


def test_score_pair_missing_entities_uses_paper_cos():
    # B 一侧无实体 → entity_cos=None → weight=paper_cos
    ents_a = [("x", [1.0, 0.0])]
    res = graph.score_pair(ents_a, [], paper_cos=0.8, alpha=0.5)
    assert res["entity_cos"] is None
    assert res["weight"] == pytest.approx(0.8)
    assert res["shared_entities"] == []


def test_score_pair_missing_paper_cos_falls_back_to_entity():
    # A1：paper_cos=None（缺 abstract 向量）→ 回退 entity_cos，不再 weight=0
    ents_a = [("x", [1.0, 0.0])]
    ents_b = [("x", [1.0, 0.0])]
    res = graph.score_pair(ents_a, ents_b, paper_cos=None, alpha=0.5)
    # 实体对 (x,x) cos=1.0 → entity_cos=1.0 → weight 回退到 entity_cos=1.0
    assert res["entity_cos"] == pytest.approx(1.0)
    assert res["weight"] == pytest.approx(1.0)


def test_score_pair_identical_entities_full_weight():
    # 完全相同实体集（≥3 个，top-3 全部命中自身对）→ entity_cos=1.0；与 paper_cos=1.0 → weight=1.0
    # 注：用 3 个正交实体；top-3 = {a-a, b-b, c-c} 三个 cos=1.0 → 均值 1.0
    ents = [("a", [1.0, 0.0, 0.0]), ("b", [0.0, 1.0, 0.0]), ("c", [0.0, 0.0, 1.0])]
    res = graph.score_pair(ents, ents, paper_cos=1.0, alpha=0.5)
    assert res["entity_cos"] == pytest.approx(1.0)
    assert res["weight"] == pytest.approx(1.0)


# ============================================================
# B2 paper_cos 下限门（evaluate_pair）：跨主题论文即使 entity_cos 高也断
# 模拟现实：MemGPT↔检测论文 paper_cos≈0.35 主题不相关却因通用术语 entity_cos 抬高误连
# ============================================================
def _node(pid, ent_names, ent_vec_map):
    """合成 graph_node（注入实体向量 cache，避 Qdrant）。"""
    return {"paper_id": pid, "top_entities": [{"name": n} for n in ent_names]}


def test_evaluate_pair_paper_cos_floor_blocks_cross_topic():
    """paper_cos 低于 floor（主题不相关）→ 即使 entity_cos 高也断（返回 None）。

    模拟 MemGPT(LLM/记忆) ↔ 检测论文：实体都含通用词（language model/transformer/attention）
    抬高 entity_cos≈1.0，但 abstract 向量不相关 paper_cos≈0.35 → 主题真不相关 → 断。
    """
    # 三对通用术语向量高度相似（抬 entity_cos 到 1.0）
    v = [1.0, 0.0]
    a = _node(1, ["language model", "transformer", "attention"], None)
    b = _node(2, ["large language models", "encoder", "self-attention"], None)
    cache = {"language model": v, "large language models": [0.99, 0.14],
             "transformer": v, "encoder": [0.98, 0.2],
             "attention": v, "self-attention": [0.97, 0.24]}
    abs_cache = {1: [1.0, 0.0], 2: [0.3, 0.95]}   # paper_cos≈0.30（主题不相关）
    # 关门（floor=None）→ weight 高 → 连；默认 floor=0.4 → paper_cos<floor 断
    assert graph.evaluate_pair(a, b, cos_threshold=0.55, alpha=0.5,
                              paper_cos_floor=None,
                              ent_cache=cache, abs_cache=abs_cache) is not None
    assert graph.evaluate_pair(a, b, cos_threshold=0.55, alpha=0.5,
                              paper_cos_floor=0.4,
                              ent_cache=cache, abs_cache=abs_cache) is None


def test_evaluate_pair_paper_cos_floor_allows_related():
    """paper_cos 高于 floor（主题相关）→ 正常连。模拟 DetCLIP 家族 paper_cos≈0.77。"""
    shared_vec = [1.0, 0.0]
    a = _node(1, ["detclip", "coco"], None)
    b = _node(2, ["detclipv2", "coco"], None)
    cache = {"detclip": shared_vec, "detclipv2": [0.95, 0.3], "coco": shared_vec}
    abs_cache = {1: [1.0, 0.0], 2: [0.8, 0.6]}   # cos≈0.98 → 高
    r = graph.evaluate_pair(a, b, cos_threshold=0.55, alpha=0.5,
                           paper_cos_floor=0.4,
                           ent_cache=cache, abs_cache=abs_cache)
    assert r is not None and r["weight"] >= 0.55


def test_evaluate_pair_paper_cos_none_not_blocked_by_floor():
    """paper_cos=None（缺 abstract 向量）→ 不卡 floor 门，靠 A1 回退 entity_cos 判断。

    防止 B2 误伤缺向量的论文（如 DetCLIPv3 缺 abstract 向量但仍应靠 entity_cos 连家族）。
    """
    shared_vec = [1.0, 0.0]
    a = _node(1, ["detclipv2", "coco"], None)
    b = _node(2, ["detclipv2", "coco"], None)
    cache = {"detclipv2": shared_vec, "coco": shared_vec}
    abs_cache = {1: [1.0, 0.0], 2: None}   # 一侧缺 → paper_cos=None
    r = graph.evaluate_pair(a, b, cos_threshold=0.55, alpha=0.5,
                           paper_cos_floor=0.4,
                           ent_cache=cache, abs_cache=abs_cache)
    assert r is not None   # paper_cos=None 不卡门，entity_cos=1.0 → 连
