"""Star-schema data warehouse + ETL (full refresh in one transaction => idempotent)."""
import sqlite3, pandas as pd
import engine

DW_SCHEMA = """
DROP TABLE IF EXISTS FactReorderDecision; DROP TABLE IF EXISTS FactInventorySnapshot; DROP TABLE IF EXISTS FactSales;
DROP TABLE IF EXISTS DimDate; DROP TABLE IF EXISTS DimProduct; DROP TABLE IF EXISTS DimStore; DROP TABLE IF EXISTS DimSupplier;
CREATE TABLE DimDate(date_key INTEGER PRIMARY KEY, full_date TEXT NOT NULL UNIQUE, year INT, month INT, day_name TEXT, is_weekend INT);
CREATE TABLE DimProduct(product_key INTEGER PRIMARY KEY, product_name TEXT NOT NULL, category TEXT, unit_cost REAL, unit_price REAL);
CREATE TABLE DimStore(store_key INTEGER PRIMARY KEY, store_name TEXT NOT NULL, city TEXT);
CREATE TABLE DimSupplier(supplier_key INTEGER PRIMARY KEY, supplier_name TEXT NOT NULL, lead_time_days INT);
-- Grain: one row per date x product x store (units sold that day)
CREATE TABLE FactSales(date_key INT REFERENCES DimDate, product_key INT REFERENCES DimProduct, store_key INT REFERENCES DimStore,
  units_sold INT, revenue REAL, cost REAL, PRIMARY KEY(date_key,product_key,store_key));
-- Grain: one row per snapshot date x product x store (stock on hand at ETL time)
CREATE TABLE FactInventorySnapshot(date_key INT REFERENCES DimDate, product_key INT REFERENCES DimProduct, store_key INT REFERENCES DimStore,
  quantity_on_hand INT, inventory_value REAL, PRIMARY KEY(date_key,product_key,store_key));
-- Grain: one row per decision date x product (all stores combined)
CREATE TABLE FactReorderDecision(date_key INT REFERENCES DimDate, product_key INT REFERENCES DimProduct, supplier_key INT REFERENCES DimSupplier,
  avg_daily_demand REAL, days_cover REAL, reorder_point REAL, target_level REAL, suggested_qty INT, estimated_cost REAL, status TEXT,
  PRIMARY KEY(date_key,product_key));
"""

def run_etl(ops_path, dw_path):
    src = sqlite3.connect(ops_path)
    # Extract
    sales = pd.read_sql("""SELECT sa.sale_date d, sa.store_id store_key, si.product_id product_key, SUM(si.quantity) units_sold,
        SUM(si.quantity*si.unit_price) revenue, SUM(si.quantity*p.unit_cost) cost
        FROM SaleItems si JOIN Sales sa USING(sale_id) JOIN Products p USING(product_id)
        GROUP BY 1,2,3""", src)
    inv = pd.read_sql("SELECT i.store_id store_key,i.product_id product_key,i.quantity quantity_on_hand,"
                      "i.quantity*p.unit_cost inventory_value FROM Inventory i JOIN Products p USING(product_id)", src)
    prod = pd.read_sql("SELECT p.product_id product_key,p.name product_name,c.name category,p.unit_cost,p.unit_price "
                       "FROM Products p JOIN Categories c USING(category_id)", src)
    store = pd.read_sql("SELECT store_id store_key,name store_name,city FROM Stores", src)
    sup = pd.read_sql("SELECT supplier_id supplier_key,name supplier_name,lead_time_days FROM Suppliers", src)
    rec = engine.recommend(engine.product_frame(src))
    psup = pd.read_sql("SELECT product_id product_key, supplier_id supplier_key FROM Products", src)
    snap = pd.to_datetime(src.execute("SELECT MAX(sale_date) FROM Sales").fetchone()[0])
    src.close()
    # Validate
    if sales.empty: raise ValueError("No sales to load")
    if (sales.units_sold <= 0).any() or (inv.quantity_on_hand < 0).any(): raise ValueError("Negative quantities")
    if not set(sales.product_key) <= set(prod.product_key): raise ValueError("Orphan product in sales")
    # Transform
    sales["date_key"] = pd.to_datetime(sales.d).dt.strftime("%Y%m%d").astype(int)
    dates = pd.DataFrame({"full_date": pd.date_range(pd.to_datetime(sales.d).min(), snap)})
    dates["date_key"] = dates.full_date.dt.strftime("%Y%m%d").astype(int)
    dates["year"], dates["month"] = dates.full_date.dt.year, dates.full_date.dt.month
    dates["day_name"] = dates.full_date.dt.day_name(); dates["is_weekend"] = (dates.full_date.dt.weekday >= 5).astype(int)
    dates["full_date"] = dates.full_date.dt.strftime("%Y-%m-%d")
    dk = int(snap.strftime("%Y%m%d")); inv["date_key"] = dk
    dec = rec.rename(columns={"product_id": "product_key", "reorder_qty": "suggested_qty", "order_cost": "estimated_cost"})
    dec = dec.merge(psup, on="product_key"); dec["date_key"] = dk
    dec["estimated_cost"] = dec.suggested_qty * dec.unit_cost
    # Load (drop + recreate + insert in one run => repeat runs never duplicate)
    dw = sqlite3.connect(dw_path); dw.executescript(DW_SCHEMA)
    for name, df in [("DimDate", dates), ("DimProduct", prod), ("DimStore", store), ("DimSupplier", sup),
        ("FactSales", sales[["date_key", "product_key", "store_key", "units_sold", "revenue", "cost"]]),
        ("FactInventorySnapshot", inv[["date_key", "product_key", "store_key", "quantity_on_hand", "inventory_value"]]),
        ("FactReorderDecision", dec[["date_key", "product_key", "supplier_key", "avg_daily_demand", "days_cover",
                                    "reorder_point", "target_level", "suggested_qty", "estimated_cost", "status"]])]:
        df.to_sql(name, dw, if_exists="append", index=False)
    counts = {t: dw.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in
              ["DimDate", "DimProduct", "DimStore", "DimSupplier", "FactSales", "FactInventorySnapshot", "FactReorderDecision"]}
    dw.commit(); dw.close()
    return counts
