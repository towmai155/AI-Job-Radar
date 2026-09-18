"""Runtime model settings and OpenAI-compatible adapter tests."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from job_radar.llm.budget import TaskBudgetContext
from job_radar.llm.runtime import (
    ModelProviderError,
    RuntimeModelGateway,
)
from job_radar.llm.settings import ModelSettingsStore, RuntimeModelSettings


def test_model_settings_store_persists_secret_locally(tmp_path: Path) -> None:
    store = ModelSettingsStore(str(tmp_path / "settings.json"))
    saved = store.save(
        RuntimeModelSettings(
            chat_provider="openai",
            chat_api_key="secret",
            chat_base_url="https://api.example.test/v1",
            chat_model="chat-model",
            embedding_provider="openai",
            embedding_api_key="secret",
            embedding_base_url="https://api.example.test/v1",
            embedding_model="embedding-model",
        )
    )

    assert saved == store.load()
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))[
        "chat_api_key"
    ] == "secret"


@pytest.mark.asyncio
async def test_gateway_calls_chat_and_embedding_endpoints(tmp_path: Path) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/embeddings"):
            payload = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"index": index, "embedding": [float(index + 1)] * 512}
                        for index, _ in enumerate(payload["input"])
                    ]
                },
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}}]},
        )

    store = ModelSettingsStore(str(tmp_path / "settings.json"))
    store.save(
        RuntimeModelSettings(
            chat_provider="custom",
            chat_api_key="secret",
            chat_base_url="https://api.example.test/v1",
            chat_model="chat-model",
            embedding_provider="custom",
            embedding_api_key="secret",
            embedding_base_url="https://api.example.test/v1",
            embedding_model="embedding-model",
        )
    )
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    gateway = RuntimeModelGateway(store, client=client)

    vectors = await gateway.embed_documents(["one", "two"])
    result = await gateway.generate_json("json", {"value": 1})
    await gateway.close()

    assert len(vectors) == 2
    assert all(len(vector) == 512 for vector in vectors)
    assert result == {"ok": True}
    assert calls == ["/v1/embeddings", "/v1/chat/completions"]


@pytest.mark.asyncio
async def test_gateway_reconciles_provider_token_usage_to_task_budget(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"ok": true}'}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 6, "total_tokens": 17},
            },
        )

    store = ModelSettingsStore(str(tmp_path / "settings.json"))
    store.save(RuntimeModelSettings(chat_provider="custom", chat_base_url="https://api.example.test/v1", chat_model="chat"))
    gateway = RuntimeModelGateway(store, client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    budget = TaskBudgetContext()
    assert await gateway.generate_json("json", {"expected_output": {"ok": True}}, budget=budget) == {"ok": True}
    assert budget.view()["tokens"] == 17
    assert budget.view()["input_tokens"] == 11
    assert budget.view()["output_tokens"] == 6
    await gateway.close()


@pytest.mark.asyncio
async def test_gateway_rejects_wrong_embedding_dimensions(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1] * 3}]})

    store = ModelSettingsStore(str(tmp_path / "settings.json"))
    store.save(
        RuntimeModelSettings(
            chat_provider="custom",
            chat_base_url="https://api.example.test/v1",
            chat_model="chat",
            embedding_provider="custom",
            embedding_base_url="https://api.example.test/v1",
            embedding_model="embed",
        )
    )
    gateway = RuntimeModelGateway(
        store, client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )

    with pytest.raises(ModelProviderError, match="512"):
        await gateway.embed_query("query")
    await gateway.close()


@pytest.mark.asyncio
async def test_gateway_batches_embedding_inputs_at_ten_items(tmp_path: Path) -> None:
    batch_sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        inputs = payload["input"]
        batch_sizes.append(len(inputs))
        assert len(inputs) <= 10
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": index, "embedding": [float(value)] * 512}
                    for index, value in enumerate(inputs)
                ]
            },
        )

    store = ModelSettingsStore(str(tmp_path / "settings.json"))
    store.save(
        RuntimeModelSettings(
            embedding_provider="dashscope",
            embedding_base_url="https://api.example.test/v1",
            embedding_model="text-embedding-v4",
        )
    )
    gateway = RuntimeModelGateway(
        store, client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )

    vectors = await gateway.embed_documents([str(index) for index in range(23)])

    assert batch_sizes == [10, 10, 3]
    assert [int(vector[0]) for vector in vectors] == list(range(23))
    await gateway.close()


@pytest.mark.asyncio
async def test_gateway_extracts_json_from_reasoning_and_markdown(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": (
                                "<think>internal reasoning</think>\n"
                                "结果如下：\n```JSON\n{\"summary\": \"复盘完成\"}\n```"
                            )
                        }
                    }
                ]
            },
        )

    store = ModelSettingsStore(str(tmp_path / "settings.json"))
    store.save(
        RuntimeModelSettings(
            chat_provider="custom",
            chat_base_url="https://api.example.test/v1",
            chat_model="chat",
        )
    )
    gateway = RuntimeModelGateway(
        store, client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )

    result = await gateway.generate_json("生成报告", {"expected_output": {"summary": "string"}})

    assert result == {"summary": "复盘完成"}
    await gateway.close()


@pytest.mark.asyncio
async def test_gateway_repairs_non_json_response_once(tmp_path: Path) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            payload = json.loads(request.content)
            assert "只能返回一个有效 JSON 对象" in payload["messages"][0]["content"]
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": "这是一份 Markdown 报告。"}}]},
            )
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"summary":"已自动修复"}'}}]},
        )

    store = ModelSettingsStore(str(tmp_path / "settings.json"))
    store.save(
        RuntimeModelSettings(
            chat_provider="custom",
            chat_base_url="https://api.example.test/v1",
            chat_model="chat",
        )
    )
    gateway = RuntimeModelGateway(
        store, client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )

    result = await gateway.generate_json("生成报告", {"expected_output": {"summary": "string"}})

    assert result == {"summary": "已自动修复"}
    assert calls == 2
    await gateway.close()


@pytest.mark.asyncio
async def test_gateway_repairs_json_that_misses_required_output_fields(tmp_path: Path) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        content = (
            '{"operation":"build_report"}'
            if calls == 1
            else '{"summary":"字段已补齐"}'
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    store = ModelSettingsStore(str(tmp_path / "settings.json"))
    store.save(
        RuntimeModelSettings(
            chat_provider="custom",
            chat_base_url="https://api.example.test/v1",
            chat_model="chat",
        )
    )
    gateway = RuntimeModelGateway(
        store, client=httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )

    result = await gateway.generate_json("生成报告", {"expected_output": {"summary": "string"}})

    assert result == {"summary": "字段已补齐"}
    assert calls == 2
    await gateway.close()
