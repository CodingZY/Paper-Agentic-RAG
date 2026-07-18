#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一次性：用 MinerU 异步 /tasks 解析 ProCal.pdf 并把 md 落盘到 paper_md/。"""
import os, time, json, requests
from pathlib import Path
from dotenv import load_dotenv

load_dotenv("D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent/.env")
M = os.getenv("MINERU_API")
pdf = Path("D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent/backend/tests/fixtures/ProCal.pdf")
md_dir = Path("D:/yanjiusheng/shixi/WeKnora-main/AAA_zy/paper_agent/paper_md")
md_dir.mkdir(parents=True, exist_ok=True)

out = md_dir / (pdf.stem + ".md")

with open(pdf, "rb") as f:
    files = {"files": (pdf.name, f, "application/pdf")}
    data = {"backend": "pipeline", "return_md": True}
    r = requests.post(M + "/tasks", files=files, data=data, timeout=60)
print("submit:", r.status_code, r.text[:120])
tid = r.json().get("task_id")
print("task_id:", tid)

for i in range(60):
    sj = requests.get(f"{M}/tasks/{tid}", timeout=30).json()
    st = sj.get("status")
    print(f"[{i}] {st}")
    if st in ("completed", "failed", "error"):
        break
    time.sleep(10)

res = requests.get(f"{M}/tasks/{tid}/result", timeout=60).json()
results = res.get("results", {})
name = list(results.keys())[0]
md = (results[name] or {}).get("md_content", "")
out.write_text(md, encoding="utf-8")
print(f"saved -> {out}  md_len={len(md)}")
