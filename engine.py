"""Decision engine: transparent reorder formulas + budget-constrained purchasing plan."""
import numpy as np, pandas as pd

def product_frame(conn):
    last = conn.execute("SELECT MAX(sale_date) FROM Sales").fetchone()[0]
    q = """SELECT p.product_id,p.name product,c.name category,s.name supplier,s.lead_time_days,
      p.unit_cost,p.unit_price,p.safety_stock,
      COALESCE((SELECT SUM(quantity) FROM Inventory i WHERE i.product_id=p.product_id),0) inventory,
      COALESCE((SELECT SUM(si.quantity) FROM SaleItems si JOIN Sales sa USING(sale_id)
        WHERE si.product_id=p.product_id AND sa.sale_date>date(?, '-30 day')),0) sold_30d
      FROM Products p JOIN Categories c USING(category_id) JOIN Suppliers s USING(supplier_id)"""
    return pd.read_sql(q, conn, params=(last,))

def recommend(df, demand_mult=1.0, lead_add=0, safety_mult=1.0, coverage_days=14, monitor_days=7):
    d = df.copy()
    inv = d.inventory.fillna(0)
    d["avg_daily_demand"] = d.sold_30d.fillna(0) / 30 * demand_mult
    d["lead_time"] = (d.lead_time_days.fillna(1) + lead_add).clip(lower=1)
    d["safety"] = d.safety_stock.fillna(0) * safety_mult
    d["days_cover"] = np.where(d.avg_daily_demand > 0, inv / d.avg_daily_demand.replace(0, np.nan), np.nan)
    d["reorder_point"] = d.avg_daily_demand * d.lead_time + d.safety
    d["target_level"] = d.avg_daily_demand * (d.lead_time + coverage_days) + d.safety
    d["reorder_qty"] = np.ceil(np.maximum(0, d.target_level - inv))  # whole units
    d["status"] = np.select([inv <= d.reorder_point, inv <= d.reorder_point + monitor_days * d.avg_daily_demand],
                            ["Reorder Now", "Monitor"], "Healthy Stock")
    d["reason"] = [
        f"{s}: stock {i:.0f} vs reorder point {r:.1f} (demand {a:.2f}/day x lead {l:.0f}d + safety {sf:.0f}); "
        + (f"cover {c:.1f} days." if c == c else "no recent demand, cover n/a.")
        + (f" Suggested order {q:.0f} units to reach target {t:.1f}." if s == "Reorder Now" else "")
        for s, i, r, a, l, sf, c, q, t in zip(d.status, inv, d.reorder_point, d.avg_daily_demand, d.lead_time,
                                              d.safety, d.days_cover, d.reorder_qty, d.target_level)]
    d["order_qty"] = np.where(d.status == "Reorder Now", d.reorder_qty, 0)
    d["order_cost"] = d.order_qty * d.unit_cost
    return d

def knapsack(values, weights, cap):
    """Exact 0/1 knapsack by dynamic programming (integer weights)."""
    n = len(values); dp = np.zeros((n + 1, cap + 1))
    for i in range(n):
        w = weights[i]; dp[i + 1] = dp[i]
        if w <= cap: dp[i + 1, w:] = np.maximum(dp[i, w:], dp[i, :cap + 1 - w] + values[i])
    sel, b = [], cap
    for i in range(n, 0, -1):
        if dp[i, b] != dp[i - 1, b]: sel.append(i - 1); b -= weights[i - 1]
    return sel

def purchase_plan(rec, budget):
    """Reorder-Now lines. Greedy = HEURISTIC (least days of cover first).
    Optimal = exact DP maximising daily revenue protected (demand x price); costs rounded UP to whole
    currency units so the budget is never exceeded."""
    c = rec[rec.order_qty > 0].copy().reset_index(drop=True)
    c["value"] = c.avg_daily_demand * c.unit_price
    budget = max(0, int(budget)); c["greedy"] = False
    left = budget
    for i in c.assign(k=c.days_cover.fillna(np.inf)).sort_values("k").index:
        if c.order_cost[i] <= left: c.loc[i, "greedy"] = True; left -= c.order_cost[i]
    w = np.ceil(c.order_cost).astype(int).tolist()
    c["optimal"] = False
    c.loc[knapsack(c.value.tolist(), w, budget) if len(c) else [], "optimal"] = True
    out = {m: dict(lines=int(c[m].sum()), spend=float(c.loc[c[m], "order_cost"].sum()),
                   value=float(c.loc[c[m], "value"].sum())) for m in ("greedy", "optimal")}
    out["needed"] = float(c.order_cost.sum())
    return c, out
