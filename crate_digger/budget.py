"""Choose the set of albums that best spends a budget."""

from __future__ import annotations

import math
import sqlite3

from .ranking import recommendations

MAX_BUDGET = 5000


def best_set(conn: sqlite3.Connection, budget: float, basis: str = "lowest",
             max_price: float | None = None, kind: str | None = None) -> dict:
    """Albums, not yet owned, that fit the budget with the most taste fit.

    Fit is squared, so one favorite counts for more than two lukewarm picks.
    Prices are rounded up to whole units, which keeps the total within budget.
    Shipping is not included.
    """
    if not 0 < budget <= MAX_BUDGET:
        raise ValueError(f"Budget must be between 0 and {MAX_BUDGET}")
    picks = [p for p in recommendations(conn, sort="taste", basis=basis,
                                        max_price=max_price, kind=kind)
             if p["price"] is not None and p["price"] <= budget]
    capacity = int(budget)
    # best[c] is (worth, chosen picks) for a spend of at most c.
    best: list[tuple[float, tuple]] = [(0.0, ())] * (capacity + 1)
    for index, pick in enumerate(picks):
        cost = max(1, math.ceil(pick["price"]))
        worth = (pick["taste"] / 100) ** 2
        for spend in range(capacity, cost - 1, -1):
            total = best[spend - cost][0] + worth
            if total > best[spend][0]:
                best[spend] = (total, best[spend - cost][1] + (index,))
    chosen = [picks[i] for i in best[capacity][1]]
    spent = round(sum(p["price"] for p in chosen), 2)
    return {"albums": chosen, "total": spent, "left": round(budget - spent, 2)}
