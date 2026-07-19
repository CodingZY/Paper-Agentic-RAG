# -*- coding: utf-8 -*-
"""v2.1 C 网格校准：真实 case2 graph_nodes 上搜 α × cos_threshold × paper_cos_floor。

正样本（应连，语义同源家族）：
  DetCLIP 家族: 486↔487, 486↔493, 487↔493
  DINO 家族:    162↔163, 162↔164, 163↔164
  GenRegionLang↔OVOD: 165↔486, 165↔487
负样本（应断，主题无关）：
  MemGPT(534) vs 视觉/检测: 534↔165, 534↔487, 534↔117, 534↔163, 534↔494, 534↔486

只读，复用已存 entity_vectors + paper_abstracts 向量，不写库不耗 token。
优化：每对 pair 只查一次 Qdrant 算 paper_cos/entity_cos 并缓存，网格遍历纯内存。
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.db import mysql
from backend.ingest import graph

POS = [(486, 487), (486, 493), (487, 493),
       (162, 163), (162, 164), (163, 164),
       (165, 486), (165, 487)]
NEG = [(534, 165), (534, 487), (534, 117), (534, 163), (534, 494), (534, 486)]

ALPHAS = [0.3, 0.5, 0.6, 0.7]
THRESHOLDS = [0.45, 0.5, 0.55, 0.6, 0.65]
FLOORS = [0.0, 0.35, 0.4, 0.45, 0.5]


def _node(pid):
    return mysql.get_graph_node(pid)


def main():
    # 1) 一次性算每对的 paper_cos + entity_cos（与参数无关，缓存复用）
    all_pairs = list(dict.fromkeys(POS + NEG))
    print(f"正样本 {len(POS)} 对（应连），负样本 {len(NEG)} 对（应断）")
    print("\n=== pair 诊断（paper_cos / entity_cos，与 α 无关）===")
    print(f"{'pair':<12} {'paper_cos':>9} {'entity_cos':>10}  期望")
    cache = {}  # pair -> (paper_cos, entity_cos)
    for p in all_pairs:
        a, b = p
        ov = graph.pair_overlap(_node(a), _node(b), alpha=0.5)
        cache[p] = (ov["paper_cos"], ov["entity_cos"])
        pc, ec = cache[p]
        print(f"{a}-{b:<6} {str(round(pc,3) if pc is not None else None):>9} "
              f"{str(round(ec,3) if ec is not None else None):>10}  {'连' if p in POS else '断'}")

    def connect(p, alpha, threshold, floor):
        pc, ec = cache[p]
        w = graph._combine_weight(pc, ec, alpha)
        if w < threshold:
            return False
        if floor and pc is not None and pc < floor:
            return False
        return True

    print("\n=== 网格搜索（正全连 + 负全断 = 理想）===")
    best = []
    for alpha in ALPHAS:
        for th in THRESHOLDS:
            for floor in FLOORS:
                if all(connect(p, alpha, th, floor) for p in POS) and \
                   all(not connect(p, alpha, th, floor) for p in NEG):
                    best.append((alpha, th, floor))
    if best:
        print(f"找到 {len(best)} 组完美参数：")
        for a, t, f in best:
            print(f"  α={a}  cos_threshold={t}  paper_cos_floor={f}")
    else:
        scored = []
        for alpha in ALPHAS:
            for th in THRESHOLDS:
                for floor in FLOORS:
                    ph = sum(connect(p, alpha, th, floor) for p in POS)
                    nh = sum(not connect(p, alpha, th, floor) for p in NEG)
                    scored.append((ph + nh, ph, nh, alpha, th, floor))
        scored.sort(reverse=True)
        print("无完美解。Top 候选（按总分降序）：")
        for s, ph, nh, a, t, f in scored[:10]:
            print(f"  α={a} th={t} floor={f}  正连{ph}/{len(POS)} 负断{nh}/{len(NEG)} (总{s}/{len(POS)+len(NEG)})")
    print("\n当前默认: α=0.5 cos_threshold=0.55 paper_cos_floor=0.4")


if __name__ == "__main__":
    main()
