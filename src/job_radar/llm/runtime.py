"""Runtime-configurable OpenAI-compatible chat and embedding gateway."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx

from job_radar.llm.budget import TaskBudgetContext
from job_radar.llm.deterministic import DeterministicModel
from job_radar.llm.embedding import FakeEmbedding
from job_radar.llm.port import LLMPort
from job_radar.llm.prompts import load_prompt
from job_radar.llm.settings import ModelSettingsStore, RuntimeModelSettings

EMBEDDING_BATCH_SIZE = 10


class ModelProviderError(RuntimeError):
    """A configured provider rejected or returned an invalid model request."""


class RuntimeModelGateway(LLMPort):
    """Read current local settings for each call so updates apply without a restart."""

    def __init__(
        self,
        store: ModelSettingsStore,
        *,
        timeout_seconds: float = 60,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._store = store
        self._timeout = timeout_seconds
        self._client = client
        self._fake_embedding = FakeEmbedding(512)
        self._fake_llm = DeterministicModel()

    async def embed_documents(self, texts: list[str], *, budget: TaskBudgetContext | None = None) -> list[list[float]]:
        settings = self._store.load()
        if settings.embedding_provider == "fake":
            if budget is not None:
                budget.reserve("embedding")
            vectors = await self._fake_embedding.embed_documents(texts)
            if budget is not None:
                budget.reconcile()
            return vectors
        return await self._embed(settings, texts, budget=budget)

    async def embed_query(self, text: str, *, budget: TaskBudgetContext | None = None) -> list[float]:
        return (await self.embed_documents([text], budget=budget))[0]

    async def generate_json(
        self, system_prompt: str, payload: dict[str, Any], *, budget: TaskBudgetContext | None = None
    ) -> dict[str, Any]:
        if budget is not None:
            budget.reserve(str(payload.get("operation", "generation")))
        settings = self._store.load()
        if settings.chat_provider == "fake":
            value = await self._fake_llm.generate_json(system_prompt, payload)
            if budget is not None:
                budget.reconcile()
            return value
        if not settings.chat_model:
            raise ModelProviderError("未配置 Chat 模型名称。")
        expected_fields = _expected_output_fields(payload)
        expected_field_names = ", ".join(expected_fields) or "由请求定义"
        response_contract = load_prompt(
            "json_response_contract.txt",
            expected_fields=expected_field_names,
        )
        strict_system_prompt = f"{system_prompt}\n\n{response_contract}"
        request_payload = {
            "model": settings.chat_model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": strict_system_prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
        }
        response = await self._post(
            settings.chat_base_url,
            settings.chat_api_key,
            "/chat/completions",
            request_payload,
        )
        if budget is not None:
            budget.reconcile(**_usage_breakdown(response))
        try:
            parsed = _parse_json_response(response)
            if _has_expected_fields(parsed, expected_fields):
                return parsed
        except ModelProviderError:
            pass
        invalid_content = _response_content(response)[:6000]

        if budget is not None:
            budget.reserve("json_repair")
        repair_response = await self._post(
            settings.chat_base_url,
            settings.chat_api_key,
            "/chat/completions",
            {
                "model": settings.chat_model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": load_prompt(
                            "json_repair.txt",
                            expected_fields=expected_field_names,
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "original_request": payload,
                                "invalid_response": invalid_content,
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
            },
        )
        if budget is not None:
            budget.reconcile(**_usage_breakdown(repair_response))
        try:
            repaired = _parse_json_response(repair_response)
            if _has_expected_fields(repaired, expected_fields):
                return repaired
            raise ModelProviderError("模型返回的 JSON 缺少必要字段。")
        except ModelProviderError as exc:
            raise ModelProviderError("模型连续两次没有返回可用的 JSON 对象。") from exc

    async def test_connection(self) -> dict[str, str]:
        settings = self._store.load()
        if settings.chat_provider == "fake" and settings.embedding_provider == "fake":
            await self.embed_query("connection test")
            return {"chat": "deterministic", "embedding": "deterministic"}
        if settings.embedding_provider != "fake":
            await self.embed_query("AI Job Radar connection test")
        if settings.chat_provider != "fake":
            await self.generate_json(
                load_prompt("connection_test.txt"),
                {"operation": "connection_test", "expected": {"ok": True}},
            )
        return {
            "chat": "deterministic" if settings.chat_provider == "fake" else "ok",
            "embedding": (
                "deterministic" if settings.embedding_provider == "fake" else "ok"
            ),
        }

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def _embed(
        self, settings: RuntimeModelSettings, texts: list[str], *, budget: TaskBudgetContext | None = None
    ) -> list[list[float]]:
        if not settings.embedding_model:
            raise ModelProviderError("未配置 Embedding 模型名称。")
        embeddings: list[list[float]] = []
        for offset in range(0, len(texts), EMBEDDING_BATCH_SIZE):
            batch = texts[offset : offset + EMBEDDING_BATCH_SIZE]
            if budget is not None:
                budget.reserve("embedding")
            response = await self._post(
                settings.embedding_base_url,
                settings.embedding_api_key,
                "/embeddings",
                {
                    "model": settings.embedding_model,
                    "input": batch,
                    "dimensions": settings.embedding_dimensions,
                },
            )
            if budget is not None:
                budget.reconcile(**_usage_breakdown(response))
            try:
                rows = sorted(response["data"], key=lambda item: int(item.get("index", 0)))
                vectors = [[float(value) for value in item["embedding"]] for item in rows]
            except (KeyError, TypeError, ValueError) as exc:
                raise ModelProviderError("Embedding 接口返回格式无效。") from exc
            if len(vectors) != len(batch):
                raise ModelProviderError("Embedding 返回数量与输入数量不一致。")
            if any(len(vector) != settings.embedding_dimensions for vector in vectors):
                raise ModelProviderError(
                    f"Embedding 必须返回 {settings.embedding_dimensions} 维向量。"
                )
            embeddings.extend(vectors)
        return embeddings

    async def _post(
        self,
        base_url: str,
        api_key: str | None,
        path: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        if not base_url:
            raise ModelProviderError("未配置模型 Base URL。")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        client = self._client or httpx.AsyncClient(timeout=self._timeout)
        owns_client = self._client is None
        try:
            response = await client.post(
                f"{base_url.rstrip('/')}{path}", headers=headers, json=payload
            )
            if response.status_code == 400 and "response_format" in payload:
                fallback_payload = {key: value for key, value in payload.items() if key != "response_format"}
                response = await client.post(
                    f"{base_url.rstrip('/')}{path}", headers=headers, json=fallback_payload
                )
            response.raise_for_status()
            value = response.json()
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:500]
            raise ModelProviderError(
                f"模型接口返回 HTTP {exc.response.status_code}: {detail}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise ModelProviderError(f"模型接口调用失败：{exc}") from exc
        finally:
            if owns_client:
                await client.aclose()
        if not isinstance(value, dict):
            raise ModelProviderError("模型接口返回格式无效。")
        return value


def _response_content(response: dict[str, Any]) -> str:
    try:
        content = response["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ModelProviderError("模型响应中缺少消息内容。") from exc
    if isinstance(content, list):
        return "".join(
            str(item.get("text", "")) if isinstance(item, dict) else str(item)
            for item in content
        )
    return str(content or "")


def _usage_value(value: Any) -> int | None:
    return int(value) if isinstance(value, int | float) and value >= 0 else None


def _usage_breakdown(response: dict[str, Any]) -> dict[str, int | None]:
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return {"tokens": None, "input_tokens": None, "output_tokens": None}
    input_tokens = _usage_value(usage.get("prompt_tokens"))
    if input_tokens is None:
        input_tokens = _usage_value(usage.get("input_tokens"))
    output_tokens = _usage_value(usage.get("completion_tokens"))
    if output_tokens is None:
        output_tokens = _usage_value(usage.get("output_tokens"))
    total = _usage_value(usage.get("total_tokens"))
    if total is None and input_tokens is not None and output_tokens is not None:
        total = input_tokens + output_tokens
    return {"tokens": total, "input_tokens": input_tokens, "output_tokens": output_tokens}


def _usage_tokens(response: dict[str, Any]) -> int | None:
    """Backward-compatible total-token helper for provider adapters and tests."""
    return _usage_breakdown(response)["tokens"]


def _parse_json_response(response: dict[str, Any]) -> dict[str, Any]:
    content = re.sub(r"<think>.*?</think>", "", _response_content(response), flags=re.DOTALL)
    cleaned = content.strip()
    try:
        exact = json.loads(cleaned)
    except json.JSONDecodeError:
        exact = None
    if isinstance(exact, dict):
        return exact

    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", cleaned):
        try:
            candidate, _ = decoder.raw_decode(cleaned[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(candidate, dict):
            return candidate
    raise ModelProviderError("模型没有返回有效的 JSON 对象。")


def _expected_output_fields(payload: dict[str, Any]) -> tuple[str, ...]:
    expected = payload.get("expected_output")
    if not isinstance(expected, dict):
        return ()
    return tuple(str(key) for key in expected)


def _has_expected_fields(value: dict[str, Any], fields: tuple[str, ...]) -> bool:
    return all(field in value for field in fields)
