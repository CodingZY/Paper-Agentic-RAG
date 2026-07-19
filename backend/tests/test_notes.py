# -*- coding: utf-8 -*-
"""方法札记 API 测试：文件系统 + front-matter。用 tmp 覆盖 notes_dir。"""
import time
import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.main import app


@pytest.fixture
def notes_dir(tmp_path, monkeypatch):
    d = tmp_path / "notes"
    d.mkdir()
    monkeypatch.setattr(config.settings, "notes_dir", d)
    return d


@pytest.fixture
def client():
    return TestClient(app)


def test_list_empty(notes_dir, client):
    r = client.get("/api/notes")
    assert r.status_code == 200
    assert r.json() == {"notes": [], "count": 0}


def test_save_and_list(notes_dir, client):
    r = client.post("/api/notes", json={
        "title": "消除模糊三步法",
        "tag": "方法",
        "content": "先定位、再锚定、最后复述。",
    })
    assert r.status_code == 200
    name = r.json()["name"]
    assert name.endswith(".md")

    r = client.get("/api/notes")
    notes = r.json()["notes"]
    assert len(notes) == 1
    assert notes[0]["title"] == "消除模糊三步法"
    assert notes[0]["tag"] == "方法"
    assert notes[0]["preview"].startswith("先定位")
    assert notes[0]["created"]  # YYYY-MM-DD


def test_get_detail(notes_dir, client):
    client.post("/api/notes", json={"title": "把论文当人深交", "tag": "心得", "content": "先读 intro。"})
    r = client.get("/api/notes")
    name = r.json()["notes"][0]["name"]
    r = client.get(f"/api/notes/{name}")
    assert r.json()["content"] == "先读 intro。"
    assert r.json()["tag"] == "心得"


def test_delete(notes_dir, client):
    client.post("/api/notes", json={"title": "删我", "tag": "灵感", "content": "x"})
    name = client.get("/api/notes").json()["notes"][0]["name"]
    r = client.delete(f"/api/notes/{name}")
    assert r.json()["deleted"] is True
    assert client.get("/api/notes").json()["count"] == 0


def test_limit(notes_dir, client):
    for i in range(5):
        client.post("/api/notes", json={"title": f"n{i}", "tag": "方法", "content": "c"})
        time.sleep(0.01)
    r = client.get("/api/notes?limit=3")
    assert len(r.json()["notes"]) == 3


def test_safe_name_no_traversal(notes_dir, client):
    r = client.post("/api/notes", json={"title": "../../etc/passwd", "tag": "方法", "content": "x"})
    name = r.json()["name"]
    assert "/" not in name and ".." not in name
