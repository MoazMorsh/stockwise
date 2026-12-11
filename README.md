# StockWise: Retail Inventory & Replenishment DSS
Academic prototype. **All data is synthetic and fictional.**

## Run
    pip install -r requirements.txt
    streamlit run app.py        # first start seeds data/operational.db and data/warehouse.db
    python -m pytest tests

## Architecture
`db_ops.py` (OLTP schema + seed) -> `dw_etl.py` (extract, validate, transform, load star schema) -> `engine.py` (decision logic) -> `app.py` (7 pages).

## Warehouse grain
- FactSales: date x product x store. FactInventorySnapshot: snapshot date x product x store. FactReorderDecision: decision date x product (all stores).
- ETL is a full refresh in one run (tables dropped and rebuilt), so repeated runs never duplicate rows.

## Decision model
demand = sold_30d/30; reorder point = demand x lead time + safety; target = demand x (lead time + coverage) + safety; qty = ceil(max(0, target - stock)).
Status: Reorder Now (stock <= ROP), Monitor (stock <= ROP + 7 days of demand), else Healthy. Zero demand gives cover n/a.
Budget plan: **Greedy = heuristic** (least cover first). **Optimal = exact 0/1 knapsack (DP)** maximising daily revenue protected (demand x price); costs rounded up so budget is never exceeded. Lines are all-or-nothing.
Assumptions: stock is pooled across stores per product; "optimal" is optimal only for this value definition.

## Deploy (Streamlit Community Cloud)
Push to GitHub, then share.streamlit.io -> New app -> select repo, main file `app.py`. SQLite writes are temporary on free hosting; databases are re-seeded on restart. No secrets needed.
