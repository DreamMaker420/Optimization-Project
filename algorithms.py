"""Main whole-horizon MILP and two feasible planning baselines."""
import math
from time import perf_counter
import numpy as np
import highspy
from scipy.sparse import coo_matrix
from crop_data import check, revenue


def greedy(d, years, alpha, cap=None):
    n, k = d.harvest.shape
    history = np.zeros((n, years + 1), dtype=int)
    history[:, 0] = d.last
    log = []
    profit = 0.0
    for t in range(1, years + 1):
        q = np.zeros(k)
        counts = np.zeros(k)
        last_two = history[:, max(0, t-2):t]
        due = (t >= 2) & ~((last_two >= 1) & (last_two <= 5)).any(axis=1)
        # Prioritize deadlines, then larger plots and finally input order.
        for i in sorted(range(n), key=lambda i: (not due[i], -d.area[i], i)):
            gain = revenue(d, q + d.harvest[i], alpha) - revenue(d, q, alpha) - d.cost[i]
            valid = d.allowed[i].copy()
            if history[i, t-1]:
                valid[history[i, t-1]] = False
            if due[i]:
                valid[0] = False
                valid[6:] = False
            if cap is not None:
                valid[1:] &= counts[1:] < cap
            if not valid.any():
                raise ValueError("bean deadline has no remaining crop slot")
            j = int(np.argmax(np.where(valid, gain, -np.inf)))
            history[i, t] = j
            counts[j] += 1
            q[j] += d.harvest[i, j]
            profit += gain[j]
        log.append((t, profit))
    return history[:, 1:].copy(), log


def anneal(d, years, alpha, seed, cfg, start):
    plan, _ = greedy(d, years, alpha)
    best, _, _ = check(d, plan, alpha)
    current = best
    best_plan = plan.copy()
    n, k = d.harvest.shape
    q = np.stack([np.bincount(plan[:, t], weights=d.harvest[np.arange(n), plan[:, t]], minlength=k)
                  for t in range(years)])
    rng = np.random.default_rng(seed)
    trace = [(0, current, best, 0)]
    accepted = 0
    total = cfg["steps"]
    for step in range(1, total + 1):
        if perf_counter() - start >= cfg["seconds"]:
            break
        i, t, j = int(rng.integers(n)), int(rng.integers(years)), int(rng.integers(k))
        old = plan[i, t]
        prev = plan[i, t-1] if t else d.last[i]
        nxt = plan[i, t+1] if t+1 < years else 0
        valid = old != j and d.allowed[i, j] and (j == 0 or (j != prev and j != nxt))
        if valid and 1 <= old <= 5 and not 1 <= j <= 5:
            hist = np.r_[d.last[i], plan[i]]
            hist[t+1] = j
            for left in range(max(0, t-1), min(t+1, years-2) + 1):
                window = hist[left:left+3]
                if not ((window >= 1) & (window <= 5)).any():
                    valid = False
                    break
        if valid:
            delta = d.cost[i, old] - d.cost[i, j]
            for crop, change in ((old, -d.harvest[i, old]), (j, d.harvest[i, j])):
                before = q[t, crop]
                after = before + change
                delta += d.price[crop] * (alpha * change + (1-alpha) *
                                          (min(after, d.demand[crop]) - min(before, d.demand[crop])))
            temp = cfg["temp_start"] * (cfg["temp_end"] / cfg["temp_start"]) ** (step / total)
            if delta >= 0 or rng.random() < math.exp(delta / temp):
                accepted += 1
                plan[i, t] = j
                q[t, old] -= d.harvest[i, old]
                q[t, j] += d.harvest[i, j]
                current += delta
                if current > best + 1e-6:
                    best, best_plan = current, plan.copy()
        if step % 500 == 0:
            trace.append((step, current, best, accepted))
    trace.append((step, current, best, accepted))
    return best_plan, trace, best


def solve(d, years, alpha, cap, cfg, log_file, start):
    """Eliminate Q, x and e by substitution. Optimize in units of 1,000 yuan."""
    n = len(d.plots)
    k = len(d.names) - 1
    y = np.arange(years*n*k, dtype=np.int32).reshape(years, n, k)
    binary = y.size
    s = binary + np.arange(years*k, dtype=np.int32).reshape(years, k)
    size = binary + s.size
    upper = np.ones(size)
    upper[:binary] = np.broadcast_to(d.allowed[:, 1:], y.shape).ravel()
    for i, j in enumerate(d.last):
        if j:
            upper[y[0, i, j-1]] = 0
    upper[binary:] = np.tile(d.demand[1:], years)
    coeff = np.r_[np.tile((alpha*d.price[1:]*d.harvest[:, 1:] - d.cost[:, 1:]).ravel(), years),
                  np.tile((1-alpha)*d.price[1:], years)] / 1000
    rr, cc, vv, lo, hi = [], [], [], [], []
    def row(index, values, lower=-np.inf, upper_bound=np.inf):
        index = np.asarray(index).ravel()
        rr.extend([len(lo)] * len(index))
        cc.extend(index)
        vv.extend(np.broadcast_to(values, index.shape))
        lo.append(lower)
        hi.append(upper_bound)
    for t in range(years):
        for i in range(n):
            row(y[t, i], 1, upper_bound=1)
            if t:
                for j in range(k):
                    row(y[t-1:t+1, i, j], 1, upper_bound=1)
                start_t = max(0, t-2)
                hist_bean = int(t == 1 and 1 <= d.last[i] <= 5)
                row(y[start_t:t+1, i, :5], 1, lower=1-hist_bean)
        for j in range(k):
            row(np.r_[y[t, :, j], s[t, j]], np.r_[-d.harvest[:, j+1], 1], upper_bound=0)
            if cap is not None:
                row(y[t, :, j], 1, upper_bound=cap)
    a = coo_matrix((vv, (rr, cc)), shape=(len(lo), size)).tocsr()
    solver = highspy.Highs()
    messages = []
    solver.cbLogging.subscribe(lambda event: messages.append(event.message))
    for key, val in dict(log_to_console=False, threads=1, random_seed=0,
                         mip_rel_gap=cfg["mip_gap"]).items():
        solver.setOptionValue(key, val)
    solver.addVars(size, np.zeros(size), upper)
    solver.changeColsCost(size, np.arange(size, dtype=np.int32), coeff)
    solver.changeColsIntegrality(binary, np.arange(binary, dtype=np.int32), np.ones(binary, np.uint8))
    solver.addRows(len(lo), np.array(lo), np.array(hi), a.nnz, a.indptr, a.indices, a.data)
    solver.setMaximize()
    try:
        initial, _ = greedy(d, years, alpha, cap)
    except ValueError:
        initial = None
    if initial is not None:
        on = (initial.T[:, :, None] == np.arange(1, k+1))
        norm = np.minimum(np.einsum("tij,ij->tj", on, d.harvest[:, 1:]), d.demand[1:])
        solver.setSolution(size, np.arange(size, dtype=np.int32), np.r_[on.ravel(), norm.ravel()])
    solver.setOptionValue("time_limit", max(.01, cfg["seconds"] - (perf_counter()-start)))
    solver.run()
    log_file.write_text("".join(messages), encoding="utf-8")
    sol, info = solver.getSolution(), solver.getInfo()
    state = solver.modelStatusToString(solver.getModelStatus())
    if not sol.value_valid or info.primal_solution_status != highspy.SolutionStatus.kSolutionStatusFeasible:
        raise RuntimeError(state)
    vals = np.asarray(sol.col_value)[:binary].reshape(y.shape)
    assert np.max(np.abs(vals - np.rint(vals))) < 1e-5
    plan = ((vals > .5) * np.arange(1, k+1)).sum(axis=2).T
    # For fixed binary decisions the continuous sales split has a closed-form optimum.
    # A time-limited incumbent can contain a non-maximal normal-price sales quantity.
    amount = np.einsum("tij,ij->tj", vals > .5, d.harvest[:, 1:])
    raw_sales = np.array(sol.col_value[binary:]).reshape(years, k)
    best_sales = np.minimum(amount, d.demand[1:])
    assert np.all(raw_sales >= -1e-5) and np.all(raw_sales <= best_sales + .01)
    sales_gain = float(np.sum((best_sales-raw_sales)*(1-alpha)*d.price[1:]))
    meta = dict(status=state, upper_yuan=info.mip_dual_bound*1000, gap=info.mip_gap,
                nodes=info.mip_node_count, solver_yuan=info.objective_function_value*1000,
                binaries=binary, continuous=s.size, rows=len(lo), greedy_start=initial is not None,
                sales_completion_yuan=sales_gain)
    return plan, meta

