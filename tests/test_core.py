import sqlite3, sys, pathlib
import numpy as np, pandas as pd, pytest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import db_ops, dw_etl, engine

@pytest.fixture(scope="module")
def paths(tmp_path_factory):
    d = tmp_path_factory.mktemp("db"); o, w = d / "o.db", d / "w.db"
    db_ops.build(o); return o, w

def test_fk_integrity(paths):
    c = sqlite3.connect(paths[0]); c.execute("PRAGMA foreign_keys=ON")
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    assert c.execute("SELECT COUNT(*) FROM Sales").fetchone()[0] == 300

def test_formulas_manual():
    df = pd.DataFrame(dict(product_id=[1], product=["a"], category="c", supplier="s", lead_time_days=[5],
        unit_cost=[2.0], unit_price=[3.0], safety_stock=[10], inventory=[40], sold_30d=[300]))
    r = engine.recommend(df).iloc[0]            # demand 10/day
    assert r.avg_daily_demand == 10 and r.days_cover == 4
    assert r.reorder_point == 60 and r.target_level == 200 and r.reorder_qty == 160
    assert r.status == "Reorder Now"

def test_zero_demand_safe():
    df = pd.DataFrame(dict(product_id=[1], product=["a"], category="c", supplier="s", lead_time_days=[5],
        unit_cost=[2.0], unit_price=[3.0], safety_stock=[10], inventory=[50], sold_30d=[0]))
    r = engine.recommend(df).iloc[0]
    assert np.isnan(r.days_cover) and r.status == "Healthy Stock" and r.reorder_qty == 0

def test_budget_respected_and_optimal_beats_greedy(paths):
    rec = engine.recommend(engine.product_frame(sqlite3.connect(paths[0])), demand_mult=1.5)
    for b in (0, 500, 2000, 10000):
        c, s = engine.purchase_plan(rec, b)
        assert s["optimal"]["spend"] <= b and s["greedy"]["spend"] <= b
        assert s["optimal"]["value"] >= s["greedy"]["value"] - 1e-9

def test_knapsack_known():
    assert sorted(engine.knapsack([60, 100, 120], [10, 20, 30], 50)) == [1, 2]

def test_etl_idempotent_and_consistent(paths):
    a = dw_etl.run_etl(*paths); b = dw_etl.run_etl(*paths)
    assert a == b
    o, w = sqlite3.connect(paths[0]), sqlite3.connect(paths[1])
    assert o.execute("SELECT SUM(quantity) FROM SaleItems").fetchone() == w.execute("SELECT SUM(units_sold) FROM FactSales").fetchone()
    assert w.execute("SELECT COUNT(*) FROM FactSales f LEFT JOIN DimDate d USING(date_key) WHERE d.date_key IS NULL").fetchone()[0] == 0

def test_all_pages_render():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(pathlib.Path(__file__).parent.parent / "app.py"), default_timeout=60).run()
    assert not at.exception
    for p in at.sidebar.radio[0].options:
        at.sidebar.radio[0].set_value(p).run(); assert not at.exception, p
