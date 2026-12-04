"""Compare the configured Gemini path with two bounded fast paths."""

import argparse
import asyncio
import json
import math
from collections import Counter
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any

from dotenv import dotenv_values
from google import genai
from google.genai import types

from backend.agents.controller import DemandProposal
from backend.agents.transport import generate, generation_config

DATA = {
    "day": 7,
    "position": {"cash_pkr": 83000, "net_profit_pkr": -17000, "receivables_pkr": 9000},
    "recent_entries": ["Owner draw", "Tools and software", "Client invoice"],
}
PROMPT = (
    "Select steady, increased, or decreased demand from the supplied business state. "
    "A loss and unpaid invoices alone do not prove increased demand. Return the JSON schema."
)


def percentile(values: list[int], fraction: float) -> int | None:
    if not values:
        return None
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)]


async def measure(
    client: genai.Client, label: str, model: str, number: int, semaphore: asyncio.Semaphore
) -> dict[str, Any]:
    async with semaphore:
        started = perf_counter()
        try:
            config = generation_config(
                model, DemandProposal.model_json_schema(), PROMPT, minimal=label != "A"
            )
            contents: types.ContentListUnion = json.dumps(DATA, separators=(",", ":"))
            if label in {"A", "B"}:
                declaration = types.FunctionDeclaration(
                    name="get_world_state", description="Read current business state."
                )
                async with asyncio.timeout(12 if label == "A" else 6):
                    response = await client.aio.models.generate_content(
                        model=model,
                        contents="Call get_world_state.",
                        config=types.GenerateContentConfig(
                            tools=[types.Tool(function_declarations=[declaration])],
                            tool_config=types.ToolConfig(
                                function_calling_config=types.FunctionCallingConfig(
                                    mode=types.FunctionCallingConfigMode.ANY,
                                    allowed_function_names=["get_world_state"],
                                )
                            ),
                            thinking_config=config.thinking_config,
                        ),
                    )
                if not response.function_calls or not response.candidates:
                    raise ValueError("Required tool call was absent.")
                turn = response.candidates[0].content
                if turn is None:
                    raise ValueError("Required tool turn was absent.")
                contents = [
                    types.Content(
                        role="user", parts=[types.Part.from_text(text="Call get_world_state.")]
                    ),
                    turn,
                    types.Content(
                        role="user",
                        parts=[
                            types.Part.from_function_response(name="get_world_state", response=DATA)
                        ],
                    ),
                ]
            result = await generate(
                client, model, contents, config, timeout_seconds=12 if label == "A" else 6
            )
            DemandProposal.model_validate_json(result.text)
            return {
                "config": label,
                "sample": number,
                "model": model,
                "status": 200,
                "total_ms": round((perf_counter() - started) * 1000),
                "ttft_ms": result.ttft_ms,
                "prompt_tokens": result.prompt_tokens,
                "output_tokens": result.output_tokens,
                "thinking_tokens": result.thinking_tokens,
                "failure": None,
            }
        except Exception as error:
            return {
                "config": label,
                "sample": number,
                "model": model,
                "status": getattr(error, "code", None),
                "total_ms": round((perf_counter() - started) * 1000),
                "failure": "timeout" if isinstance(error, TimeoutError) else type(error).__name__,
            }


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fast-model", required=True)
    parser.add_argument("--samples", type=int, default=20)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--interval", type=float, default=0)
    parser.add_argument("--output", default=".bizsim-local/gemini-latency-probe.json")
    args = parser.parse_args()
    config = dotenv_values(".env.local")
    key = config.get("GEMINI_API_KEY")
    current = config.get("GEMINI_MODEL_ID")
    if not key or not current:
        raise SystemExit("Set GEMINI_API_KEY and GEMINI_MODEL_ID in .env.local.")
    rows: list[dict[str, Any]] = []
    semaphore = asyncio.Semaphore(args.concurrency)
    client = genai.Client(api_key=key)
    try:
        for label, model in (("A", current), ("B", args.fast_model), ("C", args.fast_model)):
            samples = []
            for number in range(1, args.samples + 1):
                samples.append(await measure(client, label, model, number, semaphore))
                if args.interval:
                    await asyncio.sleep(args.interval)
            rows.extend(samples)
            success = [row for row in samples if row["failure"] is None]
            times = [row["total_ms"] for row in samples]
            print(
                json.dumps(
                    {
                        "config": label,
                        "model": model,
                        "calls": len(samples),
                        "p50_ms": median(times),
                        "p95_ms": percentile(times, 0.95),
                        "timeouts": sum(row["failure"] == "timeout" for row in samples),
                        "successes": len(success),
                        "http_statuses": dict(Counter(str(row["status"]) for row in samples)),
                        "prompt_tokens": sum(row.get("prompt_tokens", 0) for row in samples),
                        "output_tokens": sum(row.get("output_tokens", 0) for row in samples),
                        "thinking_tokens": sum(row.get("thinking_tokens", 0) for row in samples),
                    }
                ),
                flush=True,
            )
    finally:
        await client.aio.aclose()
        client.close()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
