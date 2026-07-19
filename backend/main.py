# -*- coding: utf-8 -*-
"""FastAPI 入口（README「后端工程目录结构」backend/main.py）。

挂载路由：
- /api/graph          知识图谱可视化数据（nodes + edges）/ 1跳邻居
- /static/paper_md    paper_md 静态资源（MinerU 解析图片，供前端渲染 connect_to）
CORS 放开（前端 Vite dev server 5173 跨域）。

启动：D:/Anaconda3/envs/agent_env/python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
（注意：端口 8000 与 MinerU 冲突时换 8001；MinerU 在 8000，本服务建议 8001，见 .env 注释。）
"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .config import settings
from .api import graph as graph_api
from .api import chat as chat_api
from .api import papers as papers_api
from .api import arxiv as arxiv_api
from .api import outputs as outputs_api
from .api import yuque as yuque_api
from .api import notes as notes_api
from .api import _tasks
from .db import qdrant
from .agent.tracing import flush_all

app = FastAPI(title="paper_agent API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # 本地开发：前端 Vite/任意来源
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup():
    # 幂等建 Qdrant collection（缺失/维度不匹配则建），避免首次访问报错
    try:
        qdrant.ensure_collections()
    except Exception as e:        # Qdrant 未起不阻断启动（其它接口仍可用）
        print(f"[startup] Qdrant ensure_collections 跳过: {e}")


@app.on_event("shutdown")
def _shutdown():
    # 进程退出/uvicorn 热重载前 flush langfuse 缓冲 span，防丢
    try:
        flush_all()
    except Exception as e:
        print(f"[shutdown] tracing flush 跳过: {e}")


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/tasks/{task_id}")
def poll_task(task_id: str):
    """通用任务状态轮询（上传/arxiv 下载异步任务，T6.2 状态机 + T6.4 超时兜底时间戳）。"""
    from fastapi import HTTPException
    t = _tasks.get_task(task_id)
    if t is None:
        raise HTTPException(status_code=404, detail="task 不存在或已过期")
    return t


app.include_router(graph_api.router)
app.include_router(chat_api.router)
app.include_router(papers_api.router)
app.include_router(arxiv_api.router)
app.include_router(outputs_api.router)
app.include_router(yuque_api.router)
app.include_router(notes_api.router)

# paper_md 静态资源（图片：paper_md/<stem>/images/*.jpg）
_md_dir = settings.paper_md_dir
if _md_dir.exists():
    app.mount("/static/paper_md", StaticFiles(directory=str(_md_dir)), name="paper_md")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8001, reload=True)
