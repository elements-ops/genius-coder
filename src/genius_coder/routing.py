"""Route simple steps to a cheap model and hard steps to a strong one."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from genius_coder.config import AppConfig, RoutingConfig
from genius_coder.paths import ensure_home, home


def estimate_tokens(text: str) -> int:
    return max(1, len(text or "") // 4)


def pick_role(difficulty: str, previous_failed: bool) -> str:
    if difficulty == "hard" or previous_failed:
        return "strong"
    return "cheap"


def price_for(routing: RoutingConfig, role: str) -> tuple[float, float]:
    price = routing.strong_price if role in {"strong", "planner"} else routing.cheap_price
    return price.input_per_mtok, price.output_per_mtok


def compute_cost(routing: RoutingConfig, role: str, input_tokens: int, output_tokens: int) -> float:
    input_price, output_price = price_for(routing, role)
    return (input_tokens / 1_000_000) * input_price + (output_tokens / 1_000_000) * output_price


@dataclass
class CostLedger:
    routing: RoutingConfig
    entries: list[dict] = field(default_factory=list)

    def add(
        self,
        *,
        role: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        estimated: bool,
        provider: str = "",
    ) -> dict:
        cost = compute_cost(self.routing, role, input_tokens, output_tokens)
        entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "role": role,
            "provider": provider,
            "model": model,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "estimated": estimated,
            "cost": round(cost, 8),
        }
        self.entries.append(entry)
        _append(entry)
        return entry

    def total(self) -> float:
        return round(sum(item["cost"] for item in self.entries), 8)


def charge(ledger: CostLedger | None, role: str, model: str, prompt: str, response, provider: str = "") -> None:
    if ledger is None:
        return
    usage = getattr(response, "usage", None) or {}
    estimated = not usage
    input_tokens = int(usage.get("input_tokens") or estimate_tokens(prompt))
    output_tokens = int(usage.get("output_tokens") or estimate_tokens(getattr(response, "text", "") or ""))
    ledger.add(
        role=role,
        model=model or "",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated=estimated,
        provider=provider,
    )


def read_cost_rows() -> list[dict]:
    path = home() / "costs.jsonl"
    if not path.is_file():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines()[-10000:]:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows


def read_costs(limit: int = 100) -> dict:
    path = home() / "costs.jsonl"
    if not path.is_file():
        return {"entries": [], "total": 0}
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return {"entries": rows, "total": round(sum(item.get("cost") or 0 for item in rows), 8)}


def summarize_costs(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    rows = [row for row in read_cost_rows() if str(row.get("ts") or "").startswith(month)]
    def bucket(key: str) -> list[dict]:
        totals: dict[str, dict] = {}
        for row in rows:
            name = str(row.get(key) or "")
            slot = totals.setdefault(name, {"name": name, "cost": 0.0, "input_tokens": 0, "output_tokens": 0})
            slot["cost"] += float(row.get("cost") or 0)
            slot["input_tokens"] += int(row.get("input_tokens") or 0)
            slot["output_tokens"] += int(row.get("output_tokens") or 0)
        return sorted(totals.values(), key=lambda item: item["cost"], reverse=True)

    days: dict[str, float] = {}
    for row in rows:
        day = str(row.get("ts") or "")[:10]
        days[day] = days.get(day, 0.0) + float(row.get("cost") or 0)
    spent = round(sum(float(row.get("cost") or 0) for row in rows), 8)
    return {
        "month": month,
        "spent": spent,
        "by_day": [{"name": name, "cost": round(cost, 8)} for name, cost in sorted(days.items())],
        "by_model": bucket("model"),
        "by_provider": bucket("provider"),
        "by_role": bucket("role"),
    }


class BudgetExceeded(Exception):
    pass


def budget_decision(config: AppConfig, summary: dict | None = None) -> dict:
    summary = summary or summarize_costs()
    limit = float(config.budget.monthly_limit or 0)
    spent = float(summary["spent"])
    warn_at = limit * float(config.budget.warn_ratio or 0.8)
    warning = ""
    if limit > 0 and spent >= warn_at:
        from genius_coder.i18n import t

        warning = t("budget.warning", spent=f"{spent:.4f}", limit=f"{limit:.4f}")
    blocked = bool(limit > 0 and config.budget.hard_stop and spent >= limit)
    return {"spent": spent, "limit": limit, "warning": warning, "blocked": blocked, **summary}


def build_router(config: AppConfig, factory):
    """Return role -> provider. Empty preset keeps the primary provider and only swaps the model."""
    from genius_coder.config import apply_preset

    cache: dict = {}

    def router(role: str):
        if role in {"coding", "reverse", "pentest"}:
            model = getattr(config.local, f"{role}_model", "") if config.local.enabled else ""
            if not model:
                return factory(config)
            if role in cache:
                return cache[role]
            cloned = config.model_copy(deep=True)
            apply_preset(cloned, "ollama")
            if config.local.base_url:
                cloned.provider.base_url = config.local.base_url
            cloned.provider.model = model
            cache[role] = factory(cloned)
            cache[role].model = model
            return cache[role]
        if role not in {"cheap", "strong", "planner"}:
            return factory(config)
        if role in cache:
            return cache[role]
        cloned = config.model_copy(deep=True)
        chosen = getattr(config.routing, role)
        if chosen.preset:
            apply_preset(cloned, chosen.preset)
        if chosen.model:
            cloned.provider.model = chosen.model
        cache[role] = factory(cloned)
        cache[role].model = cloned.provider.model
        return cache[role]

    return router


def role_model(config: AppConfig, role: str) -> str:
    chosen = getattr(config.routing, role)
    return chosen.model or config.provider.model


def _append(entry: dict) -> None:
    ensure_home()
    path = home() / "costs.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
