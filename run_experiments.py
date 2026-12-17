"""Run the experiments serially; write independently evaluated decisions and raw logs."""
import argparse
from dataclasses import replace
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import platform
from time import perf_counter
from importlib.metadata import version
import numpy as np
import pandas as pd
from crop_data import HERE, DATA, check, load_data
from algorithms import solve, greedy, anneal


def save_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")


def enumerate_reference(d, out, cfg):
    tiny = replace(d, plots=d.plots[:1], types=d.types[:1], area=d.area[:1], last=d.last[:1],
                   harvest=d.harvest[:1], cost=d.cost[:1], allowed=d.allowed[:1])
    best, count = -np.inf, 0
    for a, b in product(range(len(d.names)), repeat=2):
        if a == d.last[0] or (a == b and a != 0) or not any(1 <= j <= 5 for j in (d.last[0], a, b)):
            continue
        count += 1
        val = sum(d.price[j]*min(d.harvest[0, j], d.demand[j])-d.cost[0, j] for j in (a, b))
        best = max(best, val)
    plan, meta = solve(tiny, 2, 0, None, cfg, out / "reference.log", perf_counter())
    actual, violations, _ = check(tiny, plan, 0)
    assert not any(violations.values()) and abs(best-actual) < .01 and abs(meta["upper_yuan"]-best) < .01
    save_json(out / "reference.json", dict(plot=tiny.plots[0], choices=256, feasible=count,
                                           exact_yuan=best, plan=plan.tolist(), **meta))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=HERE / "results")
    parser.add_argument("--only", help="repeat a single run ID inside an existing results directory")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cfg = json.loads((HERE / "config.json").read_text())
    d = load_data()
    meta = dict(config=cfg, python=platform.python_version(), platform=platform.platform(),
                processor=platform.processor(), packages={s:version(s) for s in ["numpy","pandas","scipy","highspy","openpyxl","matplotlib"]},
                inputs={p.name: sha256(p.read_bytes()).hexdigest() for p in DATA.glob("附件*.xlsx")})
    save_json(out / "environment.json", meta)
    pd.DataFrame(dict(crop=range(1,16), name=d.names[1:], price_yuan_jin=d.price[1:], demand_jin=d.demand[1:])).to_csv(
        out/"market.csv", index=False, encoding="utf-8-sig")
    (out/"reference.log").write_text("")
    enumerate_reference(d, out, cfg)
    jobs = []
    for years, alpha in product(cfg["years"], cfg["alpha"]):
        jobs.extend((years, alpha, None, method, seed) for method, seed in
                    [("greedy", 0), ("milp", 0)] + [("sa", s) for s in cfg["seeds"]])
    jobs += [(7, alpha, cap, "milp", 0) for alpha, cap in product(cfg["alpha"], cfg["management_caps"])]
    rows = []
    for years, alpha, cap, method, seed in jobs:
        key = f"y{years}_a{alpha:g}_m{cap or 'free'}_{method}_{seed}"
        path = out / key
        if args.only and key != args.only:
            rows.append(json.loads((path/"record.json").read_text(encoding="utf-8")))
            continue
        path.mkdir(exist_ok=True)
        record = dict(run=key, years=years, alpha=alpha, cap=cap, method=method, seed=seed)
        tick = perf_counter()
        try:
            if method == "milp":
                (path/"solver.log").write_text("")
                plan, more = solve(d, years, alpha, cap, cfg, path/"solver.log", tick)
                record.update(more)
            elif method == "sa":
                plan, hist, expected = anneal(d, years, alpha, seed, cfg, tick)
                trace = pd.DataFrame(hist, columns=["step","current_yuan","best_yuan","accepted"])
            else:
                plan, hist = greedy(d, years, alpha)
                trace = pd.DataFrame(hist, columns=["completed_years","cumulative_yuan"])
            record["seconds"] = perf_counter()-tick
            profit, violations, sales = check(d, plan, alpha, cap)
            if method != "milp":
                trace.to_csv(path/"trace.csv", index=False)
            if method == "milp":
                reconstructed = record["solver_yuan"] + record["sales_completion_yuan"]
                assert abs(profit - reconstructed) < .05 and profit <= record["upper_yuan"] + .05, (profit, reconstructed)
            if method == "sa":
                assert abs(profit - expected) < .05
            assert not any(violations.values()), violations
            record.update(profit_yuan=profit, feasible=True, **violations)
            decision = pd.DataFrame(plan, columns=list(range(2024, 2024+years)))
            decision.insert(0, "crop_2023", d.last)
            decision.insert(0, "area_mu", d.area)
            decision.insert(0, "plot", d.plots)
            decision.to_csv(path/"plan.csv", index=False)
            sales.to_csv(path/"sales.csv", index=False)
        except Exception as error:
            record.update(feasible=False, error=repr(error), seconds=perf_counter()-tick)
        rows.append(record)
        save_json(path/"record.json", record)
        pd.DataFrame(rows).to_csv(out/"summary.csv", index=False)
        print(key, record.get("profit_yuan", record.get("error")), flush=True)
    pd.DataFrame(rows).to_csv(out/"summary.csv", index=False)
    if not all(r["feasible"] for r in rows):
        raise SystemExit("Some runs failed; see summary.csv")


if __name__ == "__main__":
    main()

