"""Price list and a running total of time and money for one run.

Prices are US dollars, checked December 2026. Update them here if they change:
https://platform.claude.com/docs/en/about-claude/pricing and
https://elevenlabs.io/pricing/api
"""

from dataclasses import dataclass, field

# Per million tokens: input, output, cache read. Cache writes cost 1.25x input.
CLAUDE_PRICES = {
    "claude-fable-5-2": (8.00, 40.00, 0.20),
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-opus-5": (5.00, 25.00, 0.50),
    "claude-opus-4-8": (5.00, 25.00, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-sonnet-5": (2.00, 10.00, 0.20),
}

# Per thousand characters.
ELEVENLABS_PRICES = {
    "eleven_v4": 0.08,
    "eleven_v4_turbo": 0.04,
    "eleven_v3": 0.08,
    "eleven_multilingual_v2": 0.08,
    "eleven_flash_v2_5": 0.04,
    "eleven_flash_v2": 0.04,
}


def claude_cost(model: str, usage) -> float | None:
    """Cost of one response, or None if the model has no listed price."""
    if model not in CLAUDE_PRICES:
        return None
    price_in, price_out, price_cache_read = CLAUDE_PRICES[model]
    return (
        usage.input_tokens * price_in
        + (usage.cache_creation_input_tokens or 0) * price_in * 1.25
        + (usage.cache_read_input_tokens or 0) * price_cache_read
        + usage.output_tokens * price_out
    ) / 1_000_000


def speech_cost(model: str, characters: int) -> float | None:
    price = ELEVENLABS_PRICES.get(model)
    return None if price is None else characters / 1000 * price


@dataclass
class Step:
    name: str
    model: str
    seconds: float
    cost_usd: float | None
    input_tokens: int = 0
    output_tokens: int = 0
    characters: int = 0


@dataclass
class CostTracker:
    steps: list[Step] = field(default_factory=list)

    def add(self, step: Step) -> None:
        self.steps.append(step)

    @property
    def total_usd(self) -> float:
        return sum(step.cost_usd or 0 for step in self.steps)

    @property
    def has_unknown_price(self) -> bool:
        return any(step.cost_usd is None for step in self.steps)

    def report(self) -> dict:
        return {
            "total_seconds": round(sum(step.seconds for step in self.steps), 1),
            "total_cost_usd": round(self.total_usd, 4),
            "has_unknown_price": self.has_unknown_price,
            "steps": [
                {
                    **vars(step),
                    "seconds": round(step.seconds, 1),
                    "cost_usd": None if step.cost_usd is None else round(step.cost_usd, 4),
                }
                for step in self.steps
            ],
        }

    def table(self) -> str:
        lines = [f"{'Step':<22}{'Seconds':>9}{'Cost (USD)':>12}"]
        for step in self.steps:
            cost = "unknown" if step.cost_usd is None else f"{step.cost_usd:.4f}"
            lines.append(f"{step.name:<22}{step.seconds:>9.1f}{cost:>12}")
        total = f"{self.total_usd:.4f}" + ("+" if self.has_unknown_price else "")
        seconds = sum(step.seconds for step in self.steps)
        lines.append(f"{'Total':<22}{seconds:>9.1f}{total:>12}")
        return "\n".join(lines)
