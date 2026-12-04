"""Bounded Gemini requests and measured response metadata."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from os import getenv
from time import perf_counter
from typing import Any

from google import genai
from google.genai import types

_clients: dict[asyncio.AbstractEventLoop, dict[str, genai.Client]] = {}


def new_client(key: str) -> genai.Client:
    options = types.HttpOptions(retry_options=types.HttpRetryOptions(attempts=1))
    project = getenv("GEMINI_VERTEX_PROJECT")
    if project:
        return genai.Client(
            vertexai=True,
            project=project,
            location=getenv("GEMINI_VERTEX_LOCATION") or "global",
            http_options=options,
        )
    return genai.Client(api_key=key, http_options=options)


@asynccontextmanager
async def client_pool() -> AsyncIterator[None]:
    loop = asyncio.get_running_loop()
    if loop in _clients:
        yield
        return
    clients: dict[str, genai.Client] = {}
    _clients[loop] = clients
    try:
        yield
    finally:
        _clients.pop(loop, None)
        for client in clients.values():
            await client.aio.aclose()
            client.close()


@asynccontextmanager
async def client_for_call(key: str) -> AsyncIterator[genai.Client]:
    clients = _clients.get(asyncio.get_running_loop())
    if clients is not None:
        if key not in clients:
            clients[key] = new_client(key)
        yield clients[key]
        return
    with new_client(key) as client:
        async with client.aio:
            yield client


@dataclass(frozen=True)
class Invocation:
    text: str
    model: str
    http_status: int
    latency_ms: int
    ttft_ms: int | None
    prompt_tokens: int
    output_tokens: int
    thinking_tokens: int


def thinking_config(model: str, budget: str) -> types.ThinkingConfig:
    if model.startswith("gemini-3"):
        return types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)
    return types.ThinkingConfig(thinking_budget=int(budget))


def generation_config(
    model: str, schema: dict[str, Any], prompt: str, *, minimal: bool = True
) -> types.GenerateContentConfig:
    return types.GenerateContentConfig(
        system_instruction=prompt,
        response_mime_type="application/json",
        response_json_schema=schema,
        temperature=0.1,
        max_output_tokens=int(getenv("GEMINI_MAX_OUTPUT_TOKENS", "400")),
        thinking_config=thinking_config(model, getenv("GEMINI_THINKING_BUDGET", "0"))
        if minimal
        else None,
    )


async def generate(
    client: genai.Client,
    model: str,
    contents: types.ContentListUnion,
    config: types.GenerateContentConfig,
    *,
    timeout_seconds: float = 6,
) -> Invocation:
    started = perf_counter()
    first_token: int | None = None
    parts: list[str] = []
    usage: types.GenerateContentResponseUsageMetadata | None = None
    async with asyncio.timeout(timeout_seconds):
        stream = await client.aio.models.generate_content_stream(
            model=model, contents=contents, config=config
        )
        async for chunk in stream:
            if chunk.text:
                if first_token is None:
                    first_token = round((perf_counter() - started) * 1000)
                parts.append(chunk.text)
            if chunk.usage_metadata:
                usage = chunk.usage_metadata
    return Invocation(
        text="".join(parts),
        model=model,
        http_status=200,
        latency_ms=round((perf_counter() - started) * 1000),
        ttft_ms=first_token,
        prompt_tokens=usage.prompt_token_count or 0 if usage else 0,
        output_tokens=usage.candidates_token_count or 0 if usage else 0,
        thinking_tokens=usage.thoughts_token_count or 0 if usage else 0,
    )
