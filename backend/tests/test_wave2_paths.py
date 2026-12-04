import unittest

from backend.app.ideas import analyze
from backend.app.product_runs import SimulationRuns
from backend.app.replay import replay_card_branch
from backend.engine.decision_events import CARD_TYPES, DeckProposal, validate_deck
from backend.engine.errors import RuleViolation
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import CardAnswer, IdeaReady, RunRequest


class Wave2Paths(unittest.TestCase):
    def test_defaults_match_manual_choices_and_every_card_can_replay(self) -> None:
        for blueprint in (PRODUCT.blueprint, SERVICE.blueprint):
            with self.subTest(model=blueprint.model):
                store = SimulationRuns()
                saved = store.save_blueprint(blueprint)
                ids = [
                    store.create(RunRequest(blueprint_id=saved.id, seed=2026)).id for _ in range(2)
                ]
                for day in range(30):
                    with store.reserve(ids[0], day):
                        first = store.advance(ids[0], day)
                    if card := first.pending_card:
                        self.assertEqual(first.run.day, day)
                        self.assertEqual(store.restore(ids[0]).pending_card, card)
                        store.answer_card(
                            ids[0], CardAnswer(card_id=card.id, option_id=card.default_option_id)
                        )
                        with store.reserve(ids[0], day):
                            first = store.advance(ids[0], day)
                    with store.reserve(ids[1], day):
                        automatic = store.advance(ids[1], day, auto_default=True)
                    self.assertEqual(first.run.position, automatic.run.position)
                run = store.capture(ids[0])
                validate_deck(DeckProposal(events=run.deck), blueprint.model, "en")
                self.assertEqual(len(run.card_decisions), 8)
                self.assertGreaterEqual(
                    sum(
                        CARD_TYPES[blueprint.model][event.kind].adverse
                        for event in run.applied_events
                    ),
                    3,
                )
                for card in run.decision_cards:
                    alternative = next(
                        option.id for option in card.options if option.id != card.default_option_id
                    )
                    branch = replay_card_branch(run, card.id, alternative)
                    self.assertEqual(branch.current.day, 30)
                    selected = next(
                        record for record in branch.card_decisions if record.card_id == card.id
                    )
                    self.assertEqual(selected.option_id, alternative)

    def test_automation_and_design_assumptions_change_run_economics(self) -> None:
        store = SimulationRuns()
        answers = {"name": "My business", "customers": "Businesses", "location": "Lahore"}
        results = []
        for idea in ("Healthcare workflow automation agency", "Freelance branding design agency"):
            result = analyze(idea, answers)
            assert isinstance(result, IdeaReady)
            draft = store.save_blueprint(result.blueprint)
            with self.assertRaisesRegex(RuleViolation, "Confirm your price"):
                store.create(RunRequest(blueprint_id=draft.id, seed=2026))
            confirmed = result.blueprint.model_copy(
                update={
                    "assumption_items": [
                        item.model_copy(
                            update={
                                "confirmed": True,
                                **(
                                    {"value": 100_000} if item.key == "starting_capital_pkr" else {}
                                ),
                            }
                        )
                        for item in result.blueprint.assumption_items
                    ]
                }
            )
            store.save_blueprint(confirmed, draft.id)
            run = store.create(RunRequest(blueprint_id=draft.id, seed=2026))
            for day in range(30):
                with store.reserve(run.id, day):
                    advance = store.advance(run.id, day, auto_default=True)
            self.assertEqual(run.position.cash_pkr, 100_000)
            results.append(advance.run.position)
        self.assertGreater(
            abs(results[0].opex_pkr - results[1].opex_pkr) / results[1].opex_pkr, 0.20
        )
