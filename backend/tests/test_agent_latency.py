import asyncio
import time
import unittest
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from backend.agents.background import BackgroundAgents, BufferedEvents
from backend.agents.controller import AgentCall, DemandProposal, _result_cache
from backend.agents.transport import Invocation, new_client
from backend.app.product_runs import SimulationRuns
from backend.scenarios.config import SERVICE
from backend.schemas.models import RunRequest
from backend.schemas.stream import AgentMessage, ValidationResult


class AgentLatencyTests(unittest.IsolatedAsyncioTestCase):
    def test_vertex_transport_uses_application_credentials(self) -> None:
        with (
            patch.dict(
                "os.environ",
                {
                    "GEMINI_VERTEX_PROJECT": "example-project",
                    "GEMINI_VERTEX_LOCATION": "global",
                },
            ),
            patch("backend.agents.transport.genai.Client") as client,
        ):
            new_client("developer-api-key")
        arguments = client.call_args.kwargs
        self.assertTrue(arguments["vertexai"])
        self.assertEqual(arguments["project"], "example-project")
        self.assertNotIn("api_key", arguments)

    async def test_engine_advances_while_world_and_coach_are_waiting(self) -> None:
        store = SimulationRuns()
        saved = store.save_blueprint(SERVICE.blueprint)
        state = store.create(RunRequest(blueprint_id=saved.id, seed=2026))
        manager = BackgroundAgents()
        release = asyncio.Event()
        world_waiting, coach_waiting = asyncio.Event(), asyncio.Event()
        for day in range(29):
            with store.reserve(state.id, day):
                store.advance(state.id, day, auto_default=True)

        async def delayed_world(*args: object) -> int:
            world_waiting.set()
            await release.wait()
            return 10000

        async def delayed_coach(*args: object) -> None:
            coach_waiting.set()
            await release.wait()

        with (
            patch("backend.agents.background.world", delayed_world),
            patch("backend.agents.background.coach", delayed_coach),
        ):
            archived = store.capture(state.id)
            archived.deck = []
            manager.start(store, archived)
            await asyncio.wait_for(
                asyncio.gather(world_waiting.wait(), coach_waiting.wait()), timeout=2
            )
            started = time.perf_counter()
            with store.reserve(state.id, 29):
                result = store.advance(state.id, 29, manager.demand(state.id, 30))
            manager.after_advance(store, store.capture(state.id), decision=False)
            self.assertLess(time.perf_counter() - started, 2)
            self.assertEqual(result.run.day, 30)
            self.assertFalse(release.is_set())
            release.set()
            await manager.drain()
        self.assertNotIn((state.id, 30), manager.world_results)

    async def test_late_messages_use_the_same_ordered_store(self) -> None:
        store = SimulationRuns()
        saved = store.save_blueprint(SERVICE.blueprint)
        state = store.create(RunRequest(blueprint_id=saved.id, seed=2026))
        manager = BackgroundAgents()
        with store.reserve(state.id, 0):
            store.advance(state.id, 0)
        buffer = BufferedEvents()
        buffer.emit(
            state.id,
            lambda sequence: AgentMessage(
                id=sequence,
                run_id=state.id,
                day=1,
                agent="coach",
                call_id=uuid4(),
                attempt=1,
                type="agent_message",
                summary="Review ready.",
                claims=[],
                latency_ms=5,
            ),
        )
        await manager._publish(store, state.id, 1, buffer)
        events = store.events(state.id, 0)
        self.assertEqual([entry.id for entry in events], [1, 2, 3])
        self.assertTrue(isinstance(events[-1], AgentMessage) and events[-1].late)

    async def test_superseded_review_keeps_attempt_metrics_without_stale_advice(self) -> None:
        store = SimulationRuns()
        saved = store.save_blueprint(SERVICE.blueprint)
        state = store.create(RunRequest(blueprint_id=saved.id, seed=2026))
        with store.reserve(state.id, 0):
            store.advance(state.id, 0)

        common = {"run_id": state.id, "day": 1, "agent": "coach", "call_id": uuid4(), "attempt": 1}
        buffer = BufferedEvents()
        buffer.emit(
            state.id,
            lambda sequence: ValidationResult.model_validate(
                {
                    **common,
                    "id": sequence,
                    "type": "validation_result",
                    "passed": True,
                    "latency_ms": 80,
                }
            ),
        )
        buffer.emit(
            state.id,
            lambda sequence: AgentMessage.model_validate(
                {
                    **common,
                    "id": sequence,
                    "type": "agent_message",
                    "summary": "Stale advice.",
                    "claims": [],
                    "latency_ms": 80,
                }
            ),
        )
        manager = BackgroundAgents()
        await manager._publish(store, state.id, 1, buffer, expected="superseded")
        self.assertEqual(
            [event.type for event in store.events(state.id, 0)],
            ["engine_applied", "day_advanced", "validation_result"],
        )

    async def test_retry_changes_model_and_records_metadata(self) -> None:
        store = SimulationRuns()
        saved = store.save_blueprint(SERVICE.blueprint)
        state = store.create(RunRequest(blueprint_id=saved.id, seed=17))
        buffer = BufferedEvents()
        result = Invocation('{"kind":"steady"}', "fallback-model", 200, 120, 80, 40, 8, 0)
        generate = AsyncMock(side_effect=[TimeoutError(), result])
        _result_cache.clear()
        with (
            patch.dict(
                "os.environ",
                {
                    "GEMINI_API_KEY": "test-key",
                    "GEMINI_MODEL_FAST": "fast-model",
                    "GEMINI_MODEL_FALLBACK": "fallback-model",
                },
            ),
            patch("backend.agents.controller.generate", generate),
        ):
            call = AgentCall(buffer, state, 1, "world")
            proposal = await call.ask(
                DemandProposal, "get_world_state", {"day": 0}, lambda result: None
            )
            self.assertEqual(proposal, DemandProposal(kind="steady"))
            self.assertEqual(
                [entry.args[1] for entry in generate.await_args_list],
                [
                    "fast-model",
                    "fallback-model",
                ],
            )
            validations = [entry for entry in buffer.events if isinstance(entry, ValidationResult)]
            self.assertEqual(validations[0].failure_reason, "timeout")
            self.assertEqual(validations[1].ttft_ms, 80)
            self.assertEqual(validations[1].prompt_tokens, 40)

    async def test_identical_state_uses_a_validated_cache_entry(self) -> None:
        store = SimulationRuns()
        saved = store.save_blueprint(SERVICE.blueprint)
        state = store.create(RunRequest(blueprint_id=saved.id, seed=18))
        result = Invocation('{"kind":"steady"}', "fast-model", 200, 120, 80, 40, 8, 0)
        generate = AsyncMock(return_value=result)
        _result_cache.clear()
        with (
            patch.dict(
                "os.environ", {"GEMINI_API_KEY": "test-key", "GEMINI_MODEL_FAST": "fast-model"}
            ),
            patch("backend.agents.controller.generate", generate),
        ):
            for _ in range(2):
                call = AgentCall(BufferedEvents(), state, 1, "world")
                await call.ask(DemandProposal, "get_world_state", {"day": 0}, lambda result: None)
        self.assertEqual(generate.await_count, 1)
