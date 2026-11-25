import httpx

from genius_coder.config import MemorySettings
from genius_coder.memory.embed import make_embedder
from genius_coder.memory.store import cosine, open_store
from genius_coder.paths import global_memory_dir


def test_memory_crud_and_chinese_search():
    store = open_store(global_memory_dir(), "global")
    item = store.add("构建约定", "这个仓库用 pytest，回复请用简体中文。", "测试,约定")
    assert item.id.startswith("mem_")
    assert item.source_path.endswith(".md")
    found = store.search("构建")
    assert found and found[0].id == item.id
    updated = store.update(item.id, body="这个仓库用 pytest，默认分支是 main。")
    assert "main" in updated.body
    assert store.delete(item.id) is True
    assert store.search("构建") == []


def test_memory_sync_hand_edited_markdown():
    store = open_store(global_memory_dir(), "global")
    note = store.notes / "hand.md"
    note.write_text(
        "---\n"
        "id: mem_handwritten\n"
        "title: 手工笔记\n"
        "tags: 手册\n"
        "scope: global\n"
        "created_at: 2026-01-01T00:00:00+00:00\n"
        "updated_at: 2026-01-01T00:00:00+00:00\n"
        "---\n\n"
        "部署前先看磁盘。\n",
        encoding="utf-8",
    )
    store.sync()
    found = store.search("磁盘")
    assert any(item.id == "mem_handwritten" for item in found)


def test_add_computes_embedding_when_configured():
    store = open_store(global_memory_dir(), "global")
    store.embedder = lambda text: [0.25, 0.75]
    item = store.add("向量", "这条笔记应该被写成向量。", "")
    row = store.conn.execute("SELECT vector FROM embeddings WHERE memory_id = ?", (item.id,)).fetchone()
    assert row is not None
    assert "0.25" in row["vector"]


def test_embedding_can_surface_a_note():
    store = open_store(global_memory_dir(), "global")
    alpha = store.add("甲", "完全无关的句子。", "")
    beta = store.add("乙", "另一件无关的事。", "")
    store.save_embedding(alpha.id, "test", [1.0, 0.0])
    store.save_embedding(beta.id, "test", [0.0, 1.0])
    store.embedder = lambda query: [0.0, 1.0] if "乙" in query else [1.0, 0.0]
    ranked = store.search("找乙")
    assert ranked[0].id == beta.id
    assert cosine([1, 0], [1, 0]) == 1
    assert cosine([1, 0], [0, 1]) == 0


def test_embedder_reads_openai_compatible_response():
    settings = MemorySettings(
        embedding_base_url="http://embed.test/v1",
        embedding_model="demo-embed",
        embedding_api_key_env=None,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/embeddings"
        body = request.read()
        assert b"demo-embed" in body
        return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2, 0.3]}]})

    embed = make_embedder(settings, transport=httpx.MockTransport(handler))
    assert embed is not None
    assert embed("你好") == [0.1, 0.2, 0.3]
    assert make_embedder(MemorySettings()) is None
