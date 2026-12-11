import sqlite3
from pathlib import Path
import pandas as pd, plotly.express as px, streamlit as st
import db_ops, dw_etl, engine

ROOT = Path(__file__).parent; OPS = ROOT / "data" / "operational.db"; DW = ROOT / "data" / "warehouse.db"
NAVY, PUR, MINT, AMB, COR = "#101B3B", "#6558F5", "#16BBA5", "#FFB547", "#FF6678"
COL = {"Reorder Now": COR, "Monitor": AMB, "Healthy Stock": MINT}
st.set_page_config("StockWise", "📦", layout="wide")
st.markdown(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;600;800&display=swap');
html,body,[class*=css]{{font-family:'Plus Jakarta Sans',sans-serif}}
.stApp{{background:#F6F8FC}} [data-testid=stSidebar]{{background:{NAVY}}}
[data-testid=stSidebar] *{{color:#E8ECFA!important}}
.hero{{background:linear-gradient(120deg,{NAVY},{PUR});color:#fff;padding:28px 32px;border-radius:18px;margin-bottom:20px}}
.hero h1{{color:#fff;margin:0;font-weight:800}} .hero p{{color:#D9DDFB;margin:6px 0 0}}
.kpi{{background:#fff;border-radius:14px;padding:16px 18px;box-shadow:0 4px 14px rgba(16,27,59,.07)}}
.kpi .l{{color:#6B7391;font-size:.82rem}} .kpi .v{{color:{NAVY};font-size:1.7rem;font-weight:800}} .kpi .s{{color:#6B7391;font-size:.78rem}}
.pill{{padding:3px 10px;border-radius:99px;font-size:.78rem;font-weight:600}}
.note{{background:#fff;border-left:5px solid {PUR};padding:12px 16px;border-radius:8px;margin:8px 0}}
</style>""", unsafe_allow_html=True)

(ROOT / "data").mkdir(exist_ok=True)
if not OPS.exists(): db_ops.build(OPS)
if not DW.exists(): dw_etl.run_etl(OPS, DW)

def q(path, sql, params=()):
    c = sqlite3.connect(path)
    try: return pd.read_sql(sql, c, params=params)
    finally: c.close()
def frame():
    c = sqlite3.connect(OPS)
    try: return engine.product_frame(c)
    finally: c.close()
def kpi(label, val, sub="", c=PUR):
    st.markdown(f'<div class="kpi" style="border-top:4px solid {c}"><div class="l">{label}</div><div class="v">{val}</div><div class="s">{sub}</div></div>', unsafe_allow_html=True)
def pill(s): return f'<span class="pill" style="background:{COL[s]}26;color:{COL[s]}">{s}</span>'
def hero(t, s): st.markdown(f'<div class="hero"><h1>{t}</h1><p>{s}</p></div>', unsafe_allow_html=True)
def style(fig): fig.update_layout(plot_bgcolor="white", paper_bgcolor="rgba(0,0,0,0)", font_family="Plus Jakarta Sans", margin=dict(t=40, b=10)); return fig

st.sidebar.markdown("## 📦 StockWise\nRetail Inventory & Replenishment DSS")
PAGES = ["Home", "Executive Dashboard", "Sales Analytics", "Inventory Health", "Reorder Recommendations",
         "What-if Decision Simulator", "Database & Data Warehouse Explorer"]
page = st.sidebar.radio("Navigate", PAGES, label_visibility="collapsed")
st.sidebar.caption("All data is synthetic and fictional. Academic prototype.")
base = engine.recommend(frame())

if page == "Home":
    hero("StockWise", "Know what to reorder, how much, and what you can afford. Every number is computed from the live database.")
    n = (base.status == "Reorder Now").sum()
    st.markdown(f'<div class="note"><b>Today:</b> {n} of {len(base)} products need reordering. Open <i>Reorder Recommendations</i> for the budgeted plan.</div>', unsafe_allow_html=True)
    st.markdown("**How it works:** operational SQLite DB → ETL → star-schema warehouse → transparent decision formulas → what-if scenarios.")
    st.markdown("**Formulas:** daily demand = units sold in 30 days / 30; reorder point = demand × lead time + safety stock; target = demand × (lead time + coverage days) + safety stock; suggested qty = max(0, target − stock).")

elif page == "Executive Dashboard":
    hero("Executive Dashboard", "Sales and stock risk at a glance")
    s = q(DW, "SELECT SUM(revenue) r, SUM(revenue-cost) m FROM FactSales"); v = q(DW, "SELECT SUM(inventory_value) v FROM FactInventorySnapshot")
    c = st.columns(4)
    with c[0]: kpi("Revenue (period)", f"{s.r[0]:,.0f}", "synthetic currency")
    with c[1]: kpi("Gross margin", f"{s.m[0] / s.r[0]:.1%}", "", MINT)
    with c[2]: kpi("Inventory value", f"{v.v[0]:,.0f}", "at cost", AMB)
    with c[3]: kpi("Need reorder", int((base.status == "Reorder Now").sum()), f"of {len(base)} products", COR)
    cnt = base.status.value_counts().reset_index()
    st.plotly_chart(style(px.pie(cnt, names="status", values="count", hole=.55, color="status", color_discrete_map=COL, title="Stock status")), use_container_width=True)

elif page == "Sales Analytics":
    hero("Sales Analytics", "From the data warehouse (FactSales)")
    d = q(DW, """SELECT dd.full_date, ds.store_name, dp.category, dp.product_name, f.units_sold, f.revenue
        FROM FactSales f JOIN DimDate dd USING(date_key) JOIN DimStore ds USING(store_key) JOIN DimProduct dp USING(product_key)""")
    stores = st.multiselect("Stores", sorted(d.store_name.unique()), default=sorted(d.store_name.unique()))
    d = d[d.store_name.isin(stores)]
    if d.empty: st.warning("Select at least one store.")
    else:
        t = d.groupby(["full_date", "store_name"], as_index=False).revenue.sum()
        st.plotly_chart(style(px.line(t, x="full_date", y="revenue", color="store_name", title="Daily revenue", color_discrete_sequence=[PUR, MINT, AMB])), use_container_width=True)
        a, b = st.columns(2)
        a.plotly_chart(style(px.bar(d.groupby("category", as_index=False).revenue.sum(), x="category", y="revenue", title="Revenue by category", color_discrete_sequence=[PUR])), use_container_width=True)
        b.plotly_chart(style(px.bar(d.groupby("product_name", as_index=False).units_sold.sum().nlargest(10, "units_sold"), x="units_sold", y="product_name", orientation="h", title="Top 10 products (units)", color_discrete_sequence=[MINT])), use_container_width=True)

elif page == "Inventory Health":
    hero("Inventory Health", "Days of cover versus the reorder point")
    f = st.multiselect("Status", list(COL), default=list(COL)); d = base[base.status.isin(f)].sort_values("days_cover")
    st.plotly_chart(style(px.bar(d, x="product", y="days_cover", color="status", color_discrete_map=COL, title="Days of stock cover")), use_container_width=True)
    st.dataframe(d[["product", "category", "inventory", "avg_daily_demand", "days_cover", "reorder_point", "status"]].round(2), use_container_width=True, hide_index=True)

elif page == "Reorder Recommendations":
    hero("Reorder Recommendations", "What to buy, why, and what fits the budget")
    cov = st.slider("Coverage days after lead time", 7, 45, 14)
    r = engine.recommend(frame(), coverage_days=cov); todo = r[r.status == "Reorder Now"]
    budget = st.number_input("Purchasing budget", 0, 1_000_000, 3000, 100)
    plan, s = engine.purchase_plan(r, budget)
    c = st.columns(3)
    with c[0]: kpi("Full need", f"{s['needed']:,.0f}", f"{len(plan)} lines", COR)
    with c[1]: kpi("Optimal plan spend", f"{s['optimal']['spend']:,.0f}", f"{s['optimal']['lines']} lines", MINT)
    with c[2]: kpi("Greedy plan spend", f"{s['greedy']['spend']:,.0f}", f"{s['greedy']['lines']} lines", AMB)
    st.markdown(f'<div class="note"><b>Method:</b> Greedy is a <i>heuristic</i> (lowest days of cover first). Optimal is an exact 0/1 knapsack (dynamic programming) maximising daily revenue protected: '
                f'optimal {s["optimal"]["value"]:,.1f} vs greedy {s["greedy"]["value"]:,.1f}. Costs are rounded up to whole units, so the budget is never exceeded. Lines are all-or-nothing.</div>', unsafe_allow_html=True)
    if len(plan): st.dataframe(plan[["product", "supplier", "order_qty", "order_cost", "days_cover", "value", "optimal", "greedy"]].round(2), use_container_width=True, hide_index=True)
    else: st.success("No product is at or below its reorder point.")
    for _, x in r.sort_values("days_cover").iterrows():
        st.markdown(f"{pill(x.status)} **{x['product']}**: {x.reason}", unsafe_allow_html=True)

elif page == "What-if Decision Simulator":
    hero("What-if Decision Simulator", "Change demand, lead time, safety stock and budget; compare to the base case")
    a, b = st.columns(2)
    dm = a.slider("Demand change (%)", -50, 100, 20); la = b.slider("Lead-time change (days)", -2, 10, 3)
    sm = a.slider("Safety stock multiplier", 0.0, 3.0, 1.0, .1); bud = b.number_input("Budget", 0, 1_000_000, 3000, 100)
    f = frame(); B = engine.recommend(f); S = engine.recommend(f, 1 + dm / 100, la, sm)
    _, sb = engine.purchase_plan(B, bud); ps, ss = engine.purchase_plan(S, bud)
    cmp = pd.DataFrame({"Metric": ["Reorder Now products", "Full purchasing need", "Optimal plan spend", "Revenue protected/day"],
        "Base": [(B.status == "Reorder Now").sum(), sb["needed"], sb["optimal"]["spend"], sb["optimal"]["value"]],
        "Scenario": [(S.status == "Reorder Now").sum(), ss["needed"], ss["optimal"]["spend"], ss["optimal"]["value"]]})
    cmp["Change"] = cmp.Scenario - cmp.Base
    st.dataframe(cmp.round(1), use_container_width=True, hide_index=True)
    m = pd.DataFrame({"Case": ["Base", "Scenario"], "Need": [sb["needed"], ss["needed"]], "Spend": [sb["optimal"]["spend"], ss["optimal"]["spend"]]}).melt("Case")
    st.plotly_chart(style(px.bar(m, x="variable", y="value", color="Case", barmode="group", color_discrete_sequence=[PUR, MINT])), use_container_width=True)
    chg = B[["product", "status"]].merge(S[["product", "status"]], on="product", suffixes=(" (base)", " (scenario)"))
    st.dataframe(chg[chg.iloc[:, 1] != chg.iloc[:, 2]], use_container_width=True, hide_index=True)

else:
    hero("Database & Data Warehouse Explorer", "Inspect both databases, update stock, rerun the ETL")
    t1, t2, t3 = st.tabs(["Operational DB", "Data Warehouse", "Update stock"])
    with t1:
        tb = st.selectbox("Table", ["Products", "Categories", "Suppliers", "Stores", "Inventory", "Sales", "SaleItems", "PurchaseOrders", "PurchaseOrderItems"])
        st.dataframe(q(OPS, f"SELECT * FROM {tb} LIMIT 500"), use_container_width=True, hide_index=True)
    with t2:
        tb = st.selectbox("Warehouse table", ["DimDate", "DimProduct", "DimStore", "DimSupplier", "FactSales", "FactInventorySnapshot", "FactReorderDecision"])
        st.dataframe(q(DW, f"SELECT * FROM {tb} LIMIT 500"), use_container_width=True, hide_index=True)
        sql = st.text_area("Analytical SQL (SELECT only)", "SELECT ds.store_name, SUM(f.revenue) revenue FROM FactSales f JOIN DimStore ds USING(store_key) GROUP BY 1")
        if st.button("Run query"):
            if not sql.strip().lower().startswith("select"): st.error("Only SELECT statements are allowed.")
            else:
                try: st.dataframe(q(DW, sql), use_container_width=True)
                except Exception as e: st.error(f"Query failed: {e}")
    with t3:
        sto = q(OPS, "SELECT store_id,name FROM Stores"); pr = q(OPS, "SELECT product_id,name FROM Products")
        s_ = st.selectbox("Store", sto.name); p_ = st.selectbox("Product", pr.name); n_ = st.number_input("New quantity on hand", 0, 100000, 0)
        if st.button("Save stock update"):
            c = sqlite3.connect(OPS); c.execute("UPDATE Inventory SET quantity=? WHERE store_id=? AND product_id=?",
                (int(n_), int(sto[sto.name == s_].store_id.iloc[0]), int(pr[pr.name == p_].product_id.iloc[0]))); c.commit(); c.close()
            st.success(f"Updated. ETL reloaded the warehouse: {dw_etl.run_etl(OPS, DW)}")
        if st.button("Re-run ETL"): st.success(str(dw_etl.run_etl(OPS, DW)))
        st.caption("On free cloud hosting SQLite writes are temporary; the app re-seeds on restart.")
st.caption("StockWise | Academic Prototype | Synthetic data")
