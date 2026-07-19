# -*- coding: utf-8 -*-
"""ingest/graph.py：论文级知识图谱构建（graph_edges）。

对应 TEST_PLAN 阶段 3（知识图谱构建）：
- T3.1 节点一对一（graph_nodes 已由 metadata.store_graph_node 落库，paper_id 唯一）
- T3.2 连边阈值边界：共享实体 >= min_entity_overlap(2) 且 weight >= 0.8 才连边
- T3.3 降级为 keywords：双方缺 entities 时走 keywords 重合度匹配（日志含「降级 keywords」标记）
- T3.4 级联删除（由 MySQL ON DELETE CASCADE 保证）

图谱模型（README「知识图谱」）：
- 节点 = 整篇论文（graph_nodes，与 arxiv_papers 一对一），属性来自摘要抽取的
  top_keywords / top_entities / top_summary(=abstract)。
- 连边 = 跨文档论文间关联。条件：共享实体数量 >= min_entity_overlap，且连边得分
  （按实体/关键词**文本长度加权**的重合度） >= 0.8。双方缺 entity → 降级 keywords。

权重公式（文本长度加权 Dice，取值 [0,1]，重合度越高越大；与 README「按实体/关键词文本
长度加权计算重合度」一致）：
    weight = 2 * Σ_{s∈A∩B} len(s) / ( Σ_{s∈A} len(s) + Σ_{s∈B} len(s) )
A、B 完全相同时 weight=1.0，完全不相交时 weight=0.0。

检索阶段用途（README「图谱增强检索」）：推理类问题从种子论文沿 weight>=0.8 边做 1 跳
扩展召回邻居，故本模块另提供 get_neighbors（供阶段 4 图扩展复用）。
"""
import logging
import math
from typing import Optional, List, Dict, Any, Iterable, Set, Tuple

from ..db import mysql, qdrant
from . import embed

logger = logging.getLogger("paper_agent.graph")

# ---- B3 语义化连边常量（README「语义化连边 B3」）----
SEMANTIC_ALPHA = 0.5            # weight = α·paper_cos + (1-α)·entity_cos
COS_THRESHOLD = 0.55           # 连边阈值：weight≥此值才连边（case2 校准，默认起点）
TOP_K_ENTITY = 3               # entity_cos 取 top-3 实体对均值；同时即 shared_entities tooltip
# v2.1 B2：paper_cos 下限门。有 paper_cos 且 < floor → 跨主题论文，即使 entity_cos 高也断
# （防通用术语如 'language model'/'transformer' 跨域抬高 entity_cos 误连；None 不卡防孤立）
# v2.1 C 网格校准：真实 case2 上正样本(家族)paper_cos≥0.662、负样本(MemGPT跨主题)paper_cos≤0.428，
# 0.45 居中分隔。校准脚本 backend/tests/calibrate_graph_v21.py。
PAPER_COS_FLOOR = 0.45

# ---- 旧 Dice 阈值（仅旧合成单测/注释历史；B3 后真实建图走上面 COS_THRESHOLD/SEMANTIC_ALPHA）----
MIN_ENTITY_OVERLAP = 2     # [已废弃] B3 丢弃 shared_count 计数门，保留仅为旧引用兼容
WEIGHT_THRESHOLD = 0.8     # [已废弃] 旧 Dice 阈值，保留仅为旧引用兼容
KEYWORDS_FALLBACK_MARKER = "降级 keywords"   # [已废弃] B3 不再有 keywords 降级路径

# ---- 真实语料运营阈值（B3 语义化后 = 上面 B3 常量的别名，供 graph_expand/pipeline 旧引用）----
OPERATIONAL_MIN_OVERLAP = 1            # [已废弃] 保留别名兼容 pipeline 签名
OPERATIONAL_WEIGHT_THRESHOLD = COS_THRESHOLD   # 检索图扩展走 B3 cosine 阈值
OPERATIONAL_COMBINE_KEYWORDS = False   # [已废弃] B3 不再合并 keywords


# ============================================================
# 术语集合抽取（entities/keywords → 归一化 name 集合）
# ============================================================
def _names_from_entities(entities: Any) -> Set[str]:
    """entities: list[{name,type}] | list[str] | None → 小写 name 集合。"""
    if not entities:
        return set()
    out: Set[str] = set()
    for e in entities:
        name = (e.get("name") if isinstance(e, dict) else str(e))
        name = (name or "").strip()
        if name:
            out.add(name.lower())
    return out


def _set_from_keywords(keywords: Any) -> Set[str]:
    """[已废弃·B3 不再用 keywords 路径] 保留仅防外部引用。"""
    if not keywords:
        return set()
    return {str(k).strip().lower() for k in keywords if str(k).strip()}


# ============================================================
# B3 语义相似纯函数（不依赖 Qdrant / API，可独立单测）
# weight = α·paper_cos + (1-α)·entity_cos；entity_cos 缺失→回退 paper_cos
# ============================================================
def _cosine(a: List[float], b: List[float]) -> float:
    """余弦相似度。任一为零向量（norm=0）→ 0.0（不抛错）。"""
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _entity_pair_scores(names_a: List[str], vecs_a: List[List[float]],
                        names_b: List[str], vecs_b: List[List[float]]
                        ) -> List[Dict[str, Any]]:
    """跨论文实体对全矩阵 cos，按 cos 降序返回 [{a,b,cos}, ...]。任一侧空 → []。"""
    if not (names_a and vecs_a and names_b and vecs_b):
        return []
    out: List[Dict[str, Any]] = []
    for na, va in zip(names_a, vecs_a):
        if not va:
            continue
        for nb_, vb in zip(names_b, vecs_b):
            if not vb:
                continue
            out.append({"a": na, "b": nb_, "cos": _cosine(va, vb)})
    out.sort(key=lambda x: x["cos"], reverse=True)
    return out


def _aggregate_entity(pair_scores: List[Dict[str, Any]],
                      k: int = 3) -> Tuple[float, List[Dict[str, Any]]]:
    """top-k 均值聚合：取 cos 最高的 min(k, n) 个求均值得 entity_cos，并返回该 top-k 对（降序）。

    空输入 → (0.0, [])。这 top-k 对同时即 shared_entities tooltip 内容（一份计算两用）。
    """
    if not pair_scores:
        return 0.0, []
    top = pair_scores[:k]
    score = sum(p["cos"] for p in top) / len(top)
    return score, top


def _combine_weight(paper_cos: Optional[float], entity_cos: Optional[float],
                    alpha: float) -> float:
    """weight = α·paper_cos + (1-α)·entity_cos（v2.1 A1 对称回退）。

    - 双侧都缺（None/None）→ 0.0（无任何信号，跳过）；
    - 仅一侧缺 → 回退另一侧（paper_cos 缺→用 entity_cos；entity_cos 缺→用 paper_cos）；
      对称回退修正旧 bug：旧版 paper_cos=None 直接归 0，导致缺 abstract 向量的论文即使
      entity_cos=1.0 也孤立（如 DetCLIPv3↔DetCLIPv2 实体完美匹配却被判 weight=0）。
    """
    if paper_cos is None and entity_cos is None:
        return 0.0
    if paper_cos is None:
        return float(entity_cos)
    if entity_cos is None:
        return float(paper_cos)
    return alpha * float(paper_cos) + (1.0 - alpha) * float(entity_cos)


def score_pair(ents_a: List[Tuple[str, List[float]]],
               ents_b: List[Tuple[str, List[float]]],
               paper_cos: Optional[float],
               alpha: float = 0.5) -> Dict[str, Any]:
    """B3 主逻辑：对两篇论文的实体向量对 + 论文级 cosine，算 weight 与 shared_entities(top3)。

    :param ents_a/ents_b: [(entity_name, vector)]；向量来自 entity_vectors 缓存。
    :param paper_cos: 论文级 cosine（复用 paper_abstracts.abstract_vector）；None 表示缺向量。
    :param alpha: paper_cos 权重；entity_cos 权重 = 1-alpha。
    :return: {weight, shared_entities(top3 [{a,b,cos}]), paper_cos, entity_cos}。
             entity_cos 为 None 表示一侧缺实体（weight 回退 paper_cos）。
    """
    names_a = [e[0] for e in ents_a]
    vecs_a = [e[1] for e in ents_a]
    names_b = [e[0] for e in ents_b]
    vecs_b = [e[1] for e in ents_b]
    pairs = _entity_pair_scores(names_a, vecs_a, names_b, vecs_b)
    if ents_a and ents_b and pairs:
        entity_cos, top = _aggregate_entity(pairs, k=TOP_K_ENTITY)
    else:
        entity_cos, top = None, []
    weight = _combine_weight(paper_cos, entity_cos, alpha)
    return {
        "weight": round(weight, 4),
        "shared_entities": top,
        "paper_cos": paper_cos,
        "entity_cos": entity_cos,
    }


# ============================================================
# 向量获取（B3：实体向量缓存 + 论文级 abstract 向量复用）
# ============================================================
def _entity_vec_pairs(node: Dict[str, Any],
                      cache: Optional[Dict[str, List[float]]] = None
                      ) -> List[Tuple[str, List[float]]]:
    """取节点实体 → [(name, vec)]。cache 命中则用缓存，否则按名查 qdrant.entity_vectors。

    未缓存的实体不产生向量（不参与 entity_cos；缺实体→weight 回退 paper_cos）。
    """
    names = sorted(_names_from_entities(node.get("top_entities")))
    if not names:
        return []
    if cache is not None:
        return [(n, cache[n]) for n in names if n in cache]
    ev = qdrant.get_entity_vectors(names)
    return [(n, ev[n]) for n in names if n in ev]


def pair_overlap(node_a: Dict[str, Any], node_b: Dict[str, Any],
                 alpha: float = SEMANTIC_ALPHA,
                 ent_cache: Optional[Dict[str, List[float]]] = None,
                 abs_cache: Optional[Dict[int, List[float]]] = None) -> Dict[str, Any]:
    """计算两节点的语义重叠（**不套阈值**），供测试与调试查看。

    weight = α·paper_cos + (1-α)·entity_cos：
    - paper_cos：复用 paper_abstracts.abstract_vector（缺任一 → None，weight=0）；
    - entity_cos：跨实体对 top-3 余弦均值；一侧缺实体/向量 → entity_cos=None → weight 回退 paper_cos。
    返回 {mode, weight, shared_entities(top3 [{a,b,cos}]), paper_cos, entity_cos}。
    """
    pa, pb = node_a.get("paper_id"), node_b.get("paper_id")
    if abs_cache is not None:
        va, vb = abs_cache.get(pa), abs_cache.get(pb)
    else:
        avs = qdrant.get_abstract_vectors([pa, pb])
        va, vb = avs.get(pa), avs.get(pb)
    paper_cos = _cosine(va, vb) if (va and vb) else None

    ents_a = _entity_vec_pairs(node_a, cache=ent_cache)
    ents_b = _entity_vec_pairs(node_b, cache=ent_cache)
    if not ents_a or not ents_b:
        logger.info("semantic: paper %s ↔ %s（至少一侧缺实体，weight 回退 paper_cos）", pa, pb)
    res = score_pair(ents_a, ents_b, paper_cos, alpha)
    res["mode"] = "semantic"
    return res


def evaluate_pair(node_a: Dict[str, Any], node_b: Dict[str, Any],
                  cos_threshold: float = COS_THRESHOLD,
                  alpha: float = SEMANTIC_ALPHA,
                  paper_cos_floor: Optional[float] = PAPER_COS_FLOOR,
                  ent_cache: Optional[Dict[str, List[float]]] = None,
                  abs_cache: Optional[Dict[int, List[float]]] = None
                  ) -> Optional[Dict[str, Any]]:
    """评估两节点是否连边（B3 语义 + v2.1 B2 paper_cos 下限门）。

    连边条件：weight>=cos_threshold **且** paper_cos 门通过：
    - paper_cos 缺失（None，缺 abstract 向量）→ 不卡门（A1 回退 entity_cos 判断，防孤立）；
    - paper_cos 存在但 < paper_cos_floor → 跨主题论文，即使 entity_cos 高也断（防通用术语误连）；
    - paper_cos >= floor → 正常走 weight 阈值。
    weight>=cos_threshold 返回 {shared, weight, mode, ...}，否则 None。

    无 shared_count 计数门——纯语义，精确串交集为 0 也可连边（修正 DINO 家族 Dice≈0.15 不连边失真）。
    """
    ov = pair_overlap(node_a, node_b, alpha=alpha, ent_cache=ent_cache, abs_cache=abs_cache)
    if ov["weight"] < cos_threshold:
        return None
    # B2 paper_cos 下限门：仅对有 paper_cos 的对卡（None 不卡，防缺向量孤立）
    if paper_cos_floor is not None and ov["paper_cos"] is not None \
            and ov["paper_cos"] < paper_cos_floor:
        return None
    return {"shared": ov["shared_entities"], "weight": ov["weight"], "mode": ov["mode"],
            "paper_cos": ov["paper_cos"], "entity_cos": ov["entity_cos"]}


# ============================================================
# 批量建图（B3 语义化）
# ============================================================
def build_edges(paper_ids: Optional[Iterable[int]] = None,
                cos_threshold: float = COS_THRESHOLD,
                alpha: float = SEMANTIC_ALPHA,
                paper_cos_floor: Optional[float] = PAPER_COS_FLOOR) -> int:
    """对给定论文两两算语义连边并写入 graph_edges。

    - paper_ids 为 None 时对全部 graph_nodes 建图；否则只对这些 paper 建图
      （测试隔离用，避免触碰已存的 51 篇真实论文边）。
    - 实体向量预热：先批量取 entity_vectors 命中复用，缺失者调 embed.embed_entities 一次性
      求向量并缓存（确定性 UUID5 point_id，跨重建幂等）；论文级 abstract 向量复用 paper_abstracts。
    - 幂等：先清这些 paper 涉及的旧边（delete_edges_of），再写新边。
    返回写入边数。
    """
    if paper_ids is None:
        nodes = mysql.list_graph_nodes()
        ids = [n["paper_id"] for n in nodes]
    else:
        ids = [p for p in paper_ids if p is not None]
        nodes = mysql.get_graph_nodes(ids)

    if len(nodes) < 2:
        return 0

    # 清旧边（仅这些 paper 涉及的），保证重建幂等
    for pid in ids:
        mysql.delete_edges_of(pid)

    # —— 预热实体向量（命中复用，缺失 embed 一次）——
    all_names: Set[str] = set()
    for n in nodes:
        all_names |= _names_from_entities(n.get("top_entities"))
    ent_cache: Dict[str, List[float]] = qdrant.get_entity_vectors(sorted(all_names))
    missing = [name for name in sorted(all_names) if name not in ent_cache]
    if missing:
        try:
            vecs = embed.embed_entities(missing)
        except Exception as e:  # embedding 网关失败 → 该批实体跳过，不阻断建图
            logger.warning("build_edges: embed %d 实体失败（跳过该批，entity_cos 受影响）: %s",
                            len(missing), e)
            vecs = [None] * len(missing)
        for name, vec in zip(missing, vecs):
            if vec:
                qdrant.upsert_entity_point(name, vec)
                ent_cache[name] = vec

    # —— 论文级 abstract 向量（复用 paper_abstracts）——
    abs_cache = qdrant.get_abstract_vectors([n["paper_id"] for n in nodes])

    n_edges = 0
    for i in range(len(nodes)):
        for j in range(i + 1, len(nodes)):
            a, b = nodes[i], nodes[j]
            pa, pb = a["paper_id"], b["paper_id"]
            va, vb = abs_cache.get(pa), abs_cache.get(pb)
            paper_cos = _cosine(va, vb) if (va and vb) else None
            if va is None or vb is None:
                # v2.1 A1：缺 abstract 向量不再跳过，weight 回退 entity_cos（仍可连边）
                logger.info("build_edges: paper %s↔%s 缺 abstract 向量，weight 回退 entity_cos", pa, pb)
            ents_a = _entity_vec_pairs(a, cache=ent_cache)
            ents_b = _entity_vec_pairs(b, cache=ent_cache)
            res = score_pair(ents_a, ents_b, paper_cos, alpha)
            if res["weight"] < cos_threshold:
                continue
            # B2 paper_cos 下限门：有 paper_cos 且低于 floor → 跨主题，不连（None 不卡，防缺向量孤立）
            if paper_cos_floor is not None and paper_cos is not None \
                    and paper_cos < paper_cos_floor:
                continue
            mysql.upsert_graph_edge(pa, pb, res["shared_entities"], res["weight"])
            n_edges += 1
    logger.info("build_edges(B3): %d 篇论文 → %d 条边（α=%s, weight≥%s, paper_cos_floor=%s）",
                len(nodes), n_edges, alpha, cos_threshold, paper_cos_floor)
    return n_edges


# ============================================================
# 检索阶段：1 跳邻居（供阶段 4 图扩展复用）
# ============================================================
def get_neighbors(paper_id: int, top: int = 5,
                  weight_threshold: float = COS_THRESHOLD) -> List[Dict[str, Any]]:
    """沿 graph_edges 取 weight>=阈值的 1 跳邻居，按 weight 倒序取 top。

    仅取 1 跳（2 跳引入噪声，不采用，见 README「图谱增强检索」）。阈值默认 COS_THRESHOLD
    （B3 语义 cosine 阈值；检索图扩展走 OPERATIONAL_WEIGHT_THRESHOLD=COS_THRESHOLD）。
    返回 list[{paper_id, weight, shared}]。
    """
    nbrs: List[Dict[str, Any]] = []
    for e in mysql.get_edges_of(paper_id):
        w = e.get("weight")
        if w is None or w < weight_threshold:
            continue
        other = e["dst_paper_id"] if e["src_paper_id"] == paper_id else e["src_paper_id"]
        nbrs.append({"paper_id": other, "weight": w, "shared": e.get("shared_entities")})
    nbrs.sort(key=lambda x: x["weight"], reverse=True)
    return nbrs[:top]
