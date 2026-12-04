"""Prepare and persist a validated World deck without delaying gameplay."""

import asyncio
import logging
from pathlib import Path

from backend.agents.background import BufferedEvents
from backend.agents.controller import AgentCall
from backend.app.product_runs import SimulationRun, SimulationRuns, StaleDay
from backend.engine.decision_events import CARD_TYPES, DECK_DAYS, DeckProposal, validate_deck

logger = logging.getLogger(__name__)
PROMPT = Path(__file__).with_name("prompts").joinpath("world_deck.md")


class WorldDeckPrefetch:
    def __init__(self) -> None:
        self.tasks: set[asyncio.Task[None]] = set()

    def start(self, store: SimulationRuns, run: SimulationRun) -> None:
        task = asyncio.create_task(self.prepare(store, run))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def prepare(self, store: SimulationRuns, run: SimulationRun) -> None:
        try:
            if await asyncio.to_thread(store.saved_deck, run.deck_key) is not None:
                return
            buffer = BufferedEvents()
            call = AgentCall(buffer, run.state(), 0, "world")
            types = CARD_TYPES[run.blueprint.model]
            result = await call.ask(
                DeckProposal,
                "get_event_constraints",
                {
                    "day": 0,
                    "seed": run.seed,
                    "schedule": DECK_DAYS,
                    "business_model": run.blueprint.model,
                    "locale": run.locale,
                    "event_types": {
                        name: {
                            "character": spec.character,
                            "min": spec.min_strength,
                            "max": spec.max_strength,
                            "adverse": spec.adverse,
                        }
                        for name, spec in types.items()
                    },
                },
                lambda proposal: validate_deck(proposal, run.blueprint.model, run.locale),
                system_instruction=PROMPT.read_text(encoding="utf-8"),
                output_token_limit=950,
            )
            if result is not None:
                selected = await asyncio.to_thread(store.fix_deck, run.deck_key, result.events)
                if selected == result.events:
                    call.message(
                        "عالمی واقعات طے ہو گئے ہیں۔"
                        if run.locale == "ur"
                        else "World events are ready.",
                        [],
                    )
            elif await asyncio.to_thread(store.saved_deck, run.deck_key) is None:
                await asyncio.to_thread(store.fix_deck, run.deck_key, run.deck)
            for _ in range(80):
                try:
                    await asyncio.to_thread(store.emit_buffered, run.id, buffer.events)
                except StaleDay:
                    await asyncio.sleep(0.1)
                else:
                    return
            logger.warning("World deck telemetry did not publish before its deadline.")
        except Exception:
            logger.exception("World deck prefetch failed. Using the saved or scripted deck.")

    async def stop(self) -> None:
        tasks = tuple(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


world_decks = WorldDeckPrefetch()
