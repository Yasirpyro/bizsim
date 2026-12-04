import unittest
from time import perf_counter
from typing import ClassVar
from uuid import NAMESPACE_URL, uuid5

from backend.app.assessment import (
    _break_even,
    assumptions_hash,
    score,
    score_components,
    stress_trials,
    stress_v2,
)
from backend.app.product_runs import SimulationRun, initial
from backend.engine import product
from backend.engine.risk import sustained_payback
from backend.scenarios.config import PRODUCT, SERVICE
from backend.schemas.models import AssumptionItem, Blueprint, ServiceBlueprint, StressResultV2


def assumption(key: str, value: int) -> AssumptionItem:
    return AssumptionItem(
        key=key,
        value=value,
        low=0,
        high=max(10_000, value),
        source="assumption",
        rationale="Fixed archetype calibration input.",
    )


def consulting() -> ServiceBlueprint:
    base = SERVICE.blueprint
    offer = base.services[0].model_copy(
        update={
            "name": "AI consulting project",
            "price_pkr": 50_000,
            "unit_cost_pkr": 5000,
            "hours_per_unit": 8,
        }
    )
    return base.model_copy(
        update={
            "name": "Average AI consulting",
            "starting_capital_pkr": 100_000,
            "services": [offer],
            "daily_capacity_hours": 8,
        }
    )


def archetypes() -> dict[str, Blueprint]:
    average = consulting()
    strong = average.model_copy(
        update={
            "name": "Strong consulting",
            "services": [
                average.services[0].model_copy(
                    update={
                        "price_pkr": 65_000,
                        "unit_cost_pkr": 3500,
                    }
                )
            ],
            "assumption_items": [assumption("leads_per_week", 5)],
        }
    )
    underpriced = average.model_copy(
        update={
            "name": "Underpriced consulting",
            "services": [
                average.services[0].model_copy(
                    update={
                        "price_pkr": 18_000,
                        "unit_cost_pkr": 6500,
                    }
                )
            ],
        }
    )
    overspent = PRODUCT.blueprint.model_copy(
        update={
            "name": "Overspent advertising",
            "starting_capital_pkr": 100_000,
            "marketing_cost_pkr": 5000,
        }
    )
    returns = PRODUCT.blueprint.model_copy(
        update={
            "name": "High COD returns",
            "starting_capital_pkr": 100_000,
            "assumption_items": [
                assumption("cod_share_bps", 10_000),
                assumption("cod_return_bps", 6500),
            ],
        }
    )
    no_stock = PRODUCT.blueprint.model_copy(
        update={
            "name": "No stock buffer",
            "starting_capital_pkr": 100_000,
            "initial_stock": {offer.id: 0 for offer in PRODUCT.blueprint.products},
        }
    )
    return {
        "strong": strong,
        "average": average,
        "underpriced": underpriced,
        "overspent_marketing": overspent,
        "heavy_cod_returns": returns,
        "no_stock_buffer": no_stock,
    }


def complete(blueprint: Blueprint, seed: int = 2026) -> SimulationRun:
    identifier = uuid5(NAMESPACE_URL, f"bizsim:archetype:{blueprint.name}:{seed}")
    run = SimulationRun(identifier, identifier, blueprint, seed, [initial(blueprint)])
    for _ in range(30):
        before = run.current.position.cash_pkr
        snapshot, ledger = run.calculate([], 10_000)
        if snapshot.position.cash_pkr != before + sum(line.cash_change_pkr for line in ledger):
            raise AssertionError("The archetype cash ledger did not reconcile.")
        run.snapshots.append(snapshot)
        run.ledger.extend(ledger)
        run.demand_history.append(10_000)
    return run


class ArchetypeTests(unittest.TestCase):
    runs: ClassVar[dict[str, SimulationRun]]
    stress: ClassVar[dict[str, StressResultV2]]
    scores: ClassVar[dict[str, int]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.runs = {key: complete(blueprint) for key, blueprint in archetypes().items()}
        cls.stress = {key: stress_v2(run) for key, run in cls.runs.items()}
        cls.scores = {key: score(run, cls.stress[key]) for key, run in cls.runs.items()}

    def test_score_spread_and_expected_ranking(self) -> None:
        self.assertGreaterEqual(max(self.scores.values()) - min(self.scores.values()), 40)
        self.assertGreater(self.scores["strong"], self.scores["average"])
        for key in ("underpriced", "overspent_marketing", "heavy_cod_returns", "no_stock_buffer"):
            self.assertGreater(self.scores["average"], self.scores[key], key)
        self.assertTrue(all(value < 90 for value in self.scores.values()))

    def test_non_strong_archetypes_have_real_downside(self) -> None:
        for key, tested in self.stress.items():
            with self.subTest(archetype=key):
                if key != "strong":
                    self.assertLess(tested.profit_chance_bps, 10_000)
                self.assertEqual(len(tested.histogram), 10)
                self.assertEqual(sum(item.count for item in tested.histogram), 200)
                self.assertLessEqual(tested.cash_p10, tested.cash_p50)
                self.assertLessEqual(tested.cash_p50, tested.cash_p90)
                self.assertGreaterEqual(len(tested.varied_factors), 6)

    def test_baseline_consulting_calibration(self) -> None:
        trials = stress_trials(self.runs["average"])
        margins = sorted(
            (
                profit / revenue
                for profit, revenue in zip(trials.profits, trials.revenues)
                if revenue
            )
        )
        median = margins[len(margins) // 2]
        self.assertGreaterEqual(median, -0.25)
        self.assertLessEqual(median, 0.35)
        self.assertGreaterEqual(trials.result.profit_chance_bps, 4000)
        self.assertLessEqual(trials.result.profit_chance_bps, 8000)

    def test_payback_requires_sustained_nonnegative_profit(self) -> None:
        self.assertEqual(sustained_payback([-1, 3, -2, 5, 6]), 4)
        self.assertIsNone(sustained_payback([-1, 3, -2]))
        self.assertIsNone(sustained_payback([0, 0, 0]))
        for key, run in self.runs.items():
            self.assertNotEqual(_break_even(run), 1, key)

    def test_stress_is_deterministic_and_cached(self) -> None:
        run = complete(consulting(), seed=2027)
        started = perf_counter()
        first = stress_v2(run)
        elapsed = perf_counter() - started
        self.assertLess(elapsed, 3)
        started = perf_counter()
        second = stress_v2(run)
        self.assertEqual(first, second)
        self.assertLess(perf_counter() - started, 0.05)
        components = score_components(run, first)
        self.assertEqual(sum(item.weight_bps for item in components), 10_000)
        self.assertEqual(len(components), 6)

    def test_cache_key_tracks_saved_inputs(self) -> None:
        run = self.runs["average"]
        original = assumptions_hash(run)
        changed = complete(run.blueprint.model_copy(update={"owner_draw_pkr": 45_000}))
        self.assertNotEqual(original, assumptions_hash(changed))
        duplicate = complete(run.blueprint)
        duplicate.id = uuid5(NAMESPACE_URL, "independent stress cache test")
        self.assertEqual(stress_v2(run), stress_v2(duplicate))

    def test_each_archetype_keeps_daily_finance_invariants(self) -> None:
        for key, run in self.runs.items():
            for snapshot in run.snapshots:
                with self.subTest(archetype=key, day=snapshot.day):
                    position = snapshot.position
                    self.assertEqual(
                        position.net_profit_pkr,
                        position.revenue_pkr - position.cogs_pkr - position.opex_pkr,
                    )
                    self.assertGreaterEqual(position.receivables_pkr, 0)
                    if isinstance(snapshot, product.Snapshot):
                        self.assertTrue(
                            all(value >= 0 for value in snapshot.position.stock.values())
                        )
                    else:
                        self.assertGreaterEqual(snapshot.position.capacity_hours, 0)
