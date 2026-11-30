"""
Kingdom Economy, Workforce, Taxes, Market Trading, Housing, Happiness & Productivity.
"""

from dataclasses import dataclass, field
from typing import Any

from src.core.constants import BASE_HOUSING_CAP, BASE_STORAGE_CAP, RESOURCE_ORDER, ResourceType, TaxRate


@dataclass
class EconomyState:
    resources: dict[str, float] = field(default_factory=lambda: {
        "wood": 260.0,
        "stone": 160.0,
        "food": 240.0,
        "gold": 180.0,
        "iron": 60.0,
    })
    storage_cap: int = BASE_STORAGE_CAP
    housing_cap: int = BASE_HOUSING_CAP
    population: int = 0
    villager_count: int = 0
    military_count: int = 0
    unemployed_count: int = 0

    tax_rate: TaxRate = TaxRate.NORMAL
    happiness: float = 78.0  # 0..100
    productivity: float = 1.0  # 0.5..1.35
    pop_growth_progress: float = 0.0

    # Per-minute tracked rates for Kingdom Statistics UI
    income_per_min: dict[str, float] = field(default_factory=lambda: {r.value: 0.0 for r in RESOURCE_ORDER})
    expense_per_min: dict[str, float] = field(default_factory=lambda: {r.value: 0.0 for r in RESOURCE_ORDER})
    maintenance_gold_per_min: float = 0.0
    tax_gold_per_min: float = 0.0
    food_starving: bool = False
    _accum_income: dict[str, float] = field(default_factory=lambda: {r.value: 0.0 for r in RESOURCE_ORDER})
    _accum_expense: dict[str, float] = field(default_factory=lambda: {r.value: 0.0 for r in RESOURCE_ORDER})
    _rate_timer: float = 0.0

    # Market base gold prices per 25 units
    market_prices: dict[str, float] = field(default_factory=lambda: {
        "wood": 22.0,
        "stone": 28.0,
        "food": 20.0,
        "iron": 42.0,
    })

    def can_afford(self, cost: dict[str, float]) -> bool:
        for k, v in cost.items():
            if self.resources.get(k, 0.0) < v - 1e-6:
                return False
        return True

    def spend(self, cost: dict[str, float]) -> bool:
        if not self.can_afford(cost):
            return False
        for k, v in cost.items():
            if v > 0:
                self.resources[k] = max(0.0, self.resources.get(k, 0.0) - v)
                self._accum_expense[k] = self._accum_expense.get(k, 0.0) + v
        return True

    def add_resource(self, rtype: str, amount: float) -> float:
        if amount <= 0:
            return 0.0
        cur = self.resources.get(rtype, 0.0)
        cap = float(self.storage_cap)
        added = min(amount, max(0.0, cap - cur))
        self.resources[rtype] = cur + added
        self._accum_income[rtype] = self._accum_income.get(rtype, 0.0) + added
        return added

    def consume_resource(self, rtype: str, amount: float) -> float:
        cur = self.resources.get(rtype, 0.0)
        used = min(cur, amount)
        self.resources[rtype] = cur - used
        self._accum_expense[rtype] = self._accum_expense.get(rtype, 0.0) + used
        return used

    def market_buy(self, rtype: str, amount: int = 25, market_mult: float = 1.0) -> bool:
        if rtype not in self.market_prices:
            return False
        base_price = self.market_prices[rtype] * (amount / 25.0)
        buy_cost = max(5.0, round(base_price * 1.15 / max(0.8, market_mult)))
        if not self.can_afford({"gold": buy_cost}):
            return False
        self.spend({"gold": buy_cost})
        self.add_resource(rtype, float(amount))
        self.market_prices[rtype] = min(90.0, self.market_prices[rtype] * 1.03)
        return True

    def market_sell(self, rtype: str, amount: int = 25, market_mult: float = 1.0) -> bool:
        if rtype not in self.market_prices:
            return False
        if not self.can_afford({rtype: float(amount)}):
            return False
        base_price = self.market_prices[rtype] * (amount / 25.0)
        gold_gain = max(4.0, round(base_price * 0.85 * market_mult))
        self.spend({rtype: float(amount)})
        self.add_resource("gold", gold_gain)
        self.market_prices[rtype] = max(10.0, self.market_prices[rtype] * 0.97)
        return True

    def update_rates(
        self,
        dt: float,
        maintenance_gold_per_sec: float,
        tax_mult: float,
        happiness_bonus: float,
        under_attack: bool,
    ) -> None:
        # Collect taxes proportional to villager count and tax rate
        tax_per_villager = {
            TaxRate.LOW: 0.10,
            TaxRate.NORMAL: 0.22,
            TaxRate.HIGH: 0.38,
        }[self.tax_rate]
        tax_income_sec = self.villager_count * tax_per_villager * tax_mult * (0.5 + 0.5 * (self.happiness / 100.0))
        self.add_resource("gold", tax_income_sec * dt)
        self.tax_gold_per_min = tax_income_sec * 60.0
        self.maintenance_gold_per_min = maintenance_gold_per_sec * 60.0

        # Apply building maintenance drain
        if maintenance_gold_per_sec > 0.0:
            self.consume_resource("gold", maintenance_gold_per_sec * dt)

        # Compute target happiness
        target_happy = 74.0 + happiness_bonus
        if self.tax_rate == TaxRate.LOW:
            target_happy += 12.0
        elif self.tax_rate == TaxRate.HIGH:
            target_happy -= 16.0
        if self.housing_cap > self.population:
            target_happy += min(10.0, (self.housing_cap - self.population) * 1.5)
        elif self.housing_cap <= self.population:
            target_happy -= 8.0
        if self.food_starving or self.resources.get("food", 0.0) < 10.0:
            target_happy -= 25.0
        if under_attack:
            target_happy -= 10.0

        target_happy = max(10.0, min(100.0, target_happy))
        self.happiness += (target_happy - self.happiness) * min(1.0, dt * 0.4)

        # Productivity scales smoothly with kingdom happiness (0.55x at miserable -> 1.25x at joyful)
        self.productivity = 0.55 + 0.70 * (self.happiness / 100.0)

        # Track 5-second rolling per-minute averages
        self._rate_timer += dt
        if self._rate_timer >= 5.0:
            factor = 60.0 / self._rate_timer
            for k in self.income_per_min:
                self.income_per_min[k] = round(self._accum_income.get(k, 0.0) * factor, 1)
                self.expense_per_min[k] = round(self._accum_expense.get(k, 0.0) * factor, 1)
                self._accum_income[k] = 0.0
                self._accum_expense[k] = 0.0
            self._rate_timer = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "resources": dict(self.resources),
            "storage_cap": self.storage_cap,
            "housing_cap": self.housing_cap,
            "tax_rate": self.tax_rate.value,
            "happiness": self.happiness,
            "pop_growth_progress": self.pop_growth_progress,
            "market_prices": dict(self.market_prices),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EconomyState":
        eco = cls()
        eco.resources = {k: float(v) for k, v in data["resources"].items()}
        eco.storage_cap = data.get("storage_cap", BASE_STORAGE_CAP)
        eco.housing_cap = data.get("housing_cap", BASE_HOUSING_CAP)
        eco.tax_rate = TaxRate(data.get("tax_rate", "normal"))
        eco.happiness = data.get("happiness", 75.0)
        eco.pop_growth_progress = data.get("pop_growth_progress", 0.0)
        eco.market_prices = dict(data.get("market_prices", eco.market_prices))
        return eco
