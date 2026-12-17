"""Read the original contest attachments and evaluate whole-plot planting plans."""
from dataclasses import dataclass
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE.parent
LAND = ("平旱地", "梯田", "山坡地")


@dataclass
class Instance:
    plots: list
    types: list
    names: list
    area: np.ndarray
    last: np.ndarray
    harvest: np.ndarray  # whole-plot harvest in jin (斤)
    cost: np.ndarray
    price: np.ndarray
    demand: np.ndarray
    allowed: np.ndarray


def load_data():
    land = pd.read_excel(DATA / "附件1.xlsx", sheet_name=0).iloc[:, :3].copy()
    land.columns = ["plot", "type", "area"]
    land["type"] = land["type"].str.strip()
    land = land[land["type"].isin(LAND)]
    stats = pd.read_excel(DATA / "附件2.xlsx", sheet_name=1).iloc[:, 1:8].copy()
    stats.columns = ["id", "name", "type", "season", "yield", "cost", "price"]
    stats = stats[stats["type"].str.strip().isin(LAND) & (stats["season"].str.strip() == "单季")]
    stats = stats.set_index(["type", "id"], verify_integrity=True)
    hist = pd.read_excel(DATA / "附件2.xlsx", sheet_name=0).iloc[:, :5].copy()
    hist.columns = ["plot", "id", "name", "group", "area"]
    hist["plot"] = hist["plot"].ffill()
    hist = hist[hist["plot"].isin(land["plot"])].set_index("plot", verify_integrity=True).loc[land["plot"]]
    area = land["area"].to_numpy(float)
    last = hist["id"].to_numpy(int)
    assert len(area) == 26 and area.sum() == 1092 and np.array_equal(area, hist["area"].values)
    n, k = len(area), 15
    production, cost = np.zeros((2, n, k + 1))
    price = np.zeros(k + 1)
    names = ["休耕"]
    allowed = np.ones((n, k + 1), dtype=bool)
    for j in range(1, k + 1):
        names.append(str(stats.loc[(LAND[0], j), "name"]).strip())
        prices = set()
        for i, kind in enumerate(land["type"]):
            row = stats.loc[(kind, j)]
            production[i, j] = area[i] * row["yield"]
            cost[i, j] = area[i] * row["cost"]
            lo, hi = map(float, row["price"].strip().split("-"))
            prices.add((lo + hi) / 2)
        assert len(prices) == 1
        price[j] = prices.pop()
    demand = np.bincount(last, weights=production[np.arange(n), last], minlength=k + 1)
    return Instance(list(land["plot"]), list(land["type"]), names, area, last,
                    production, cost, price, demand, allowed)


def revenue(d, q, alpha):
    return d.price * (np.minimum(q, d.demand) + alpha * np.maximum(q - d.demand, 0))


def check(d, plan, alpha, cap=None):
    """Validate discrete decisions, reconstruct sales/cost from scratch by plot and year."""
    n, years = plan.shape
    if n != len(d.plots) or not np.issubdtype(plan.dtype, np.integer) or np.any((plan < 0) | (plan >= len(d.names))):
        raise ValueError("invalid plot choice")
    history = np.column_stack([d.last, plan])
    repeat = ((history[:, 1:] == history[:, :-1]) & (plan != 0)).sum()
    beans = (history >= 1) & (history <= 5)
    missing = sum((~beans[:, t:t+3].any(axis=1)).sum() for t in range(years - 1))
    unsuitable = (~d.allowed[np.arange(n)[:, None], plan]).sum()
    records = []
    over = 0
    for t in range(years):
        chosen = plan[:, t]
        for j in range(1, len(d.names)):
            where = np.flatnonzero(chosen == j)
            q = d.harvest[where, j].sum()
            s = min(q, d.demand[j])
            e = q - s
            cost = d.cost[where, j].sum()
            value = d.price[j] * (s + alpha * e) - cost
            over += max(0, len(where) - cap) if cap is not None else 0
            records.append((2024 + t, j, len(where), d.area[where].sum(), q, s, e, cost, value))
    sales = pd.DataFrame(records, columns=["year", "crop", "plots", "area_mu", "production_jin", "normal_jin",
                                           "excess_jin", "cost_yuan", "profit_yuan"])
    violations = dict(repeat=int(repeat), bean_window=int(missing), unsuitable=int(unsuitable), cap_violations=int(over))
    return float(sales.profit_yuan.sum()), violations, sales

