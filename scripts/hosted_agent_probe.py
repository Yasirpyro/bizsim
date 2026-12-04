"""Run the acceptance probe through a deployed backend and its event stream."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from threading import Event
from time import perf_counter
from typing import Any
from urllib.request import Request, urlopen

from dotenv import dotenv_values

from backend.agents.controller import CHECKPOINTS
from backend.app.firestore_runs import event_schema
from backend.schemas.models import Blueprint
from backend.schemas.stream import StreamEvent


class HostedProbe:
    def __init__(self, origin: str, environment: str) -> None:
        token = dotenv_values(environment).get("BIZSIM_PROXY_TOKEN")
        if not token:
            raise ValueError("The deployment settings file has no API proxy token.")
        self.origin = origin.rstrip("/")
        self.headers = {"x-bizsim-proxy-key": token}

    def request(self, path: str, data: dict[str, Any] | None = None) -> Any:
        request = Request(
            self.origin + path,
            data=json.dumps(data).encode() if data is not None else None,
            headers={**self.headers, "Content-Type": "application/json"},
        )
        with urlopen(request, timeout=25) as response:
            return json.load(response)

    def keep_stream(self, path: str, ready: Event, stop: Event) -> None:
        request = Request(self.origin + path, headers=self.headers)
        with urlopen(request, timeout=20) as response:
            if not response.headers["Content-Type"].startswith("text/event-stream"):
                raise ValueError("The hosted API did not return an event stream.")
            ready.set()
            for _ in response:
                if stop.is_set():
                    return

    @asynccontextmanager
    async def listen(self, path: str) -> AsyncIterator[None]:
        ready, stop = Event(), Event()
        stream = asyncio.create_task(
            asyncio.to_thread(self.keep_stream, path + "/stream", ready, stop)
        )
        try:
            if not await asyncio.to_thread(ready.wait, 20):
                if stream.done():
                    await stream
                raise TimeoutError("The hosted event stream did not open.")
            yield
        finally:
            stop.set()
            await stream

    async def run(
        self, blueprint: Blueprint, seed: int, interval: float
    ) -> tuple[list[StreamEvent], list[int]]:
        saved = await asyncio.to_thread(
            self.request, "/blueprints", blueprint.model_dump(mode="json")
        )
        state = await asyncio.to_thread(
            self.request, "/runs", {"blueprint_id": saved["id"], "seed": seed}
        )
        path = f"/runs/{state['id']}"
        advance_ms = []
        async with self.listen(path):
            for day in range(1, 31):
                await asyncio.sleep(interval)
                started = perf_counter()
                result = await asyncio.to_thread(
                    self.request, path + "/advance", {"expected_day": day - 1}
                )
                advance_ms.append(round((perf_counter() - started) * 1000))
                if result["run"]["day"] != day:
                    raise ValueError(f"The hosted run did not advance to day {day}.")
            events = await self.finished_events(path)
        return events, advance_ms

    async def finished_events(self, path: str) -> list[StreamEvent]:
        expected = {(agent, day) for agent in ("world", "coach") for day in CHECKPOINTS}
        for _ in range(20):
            rows = await asyncio.to_thread(self.request, path + "/log")
            done = {
                (row["agent"], row["day"])
                for row in rows
                if row["type"] in {"agent_message", "fallback_used"}
                or (row["type"] == "validation_result" and row["passed"])
            }
            if expected <= done:
                return [event_schema.validate_python(row) for row in rows]
            await asyncio.sleep(1)
        raise TimeoutError(f"Agent checkpoints did not finish: {sorted(expected - done)}")
