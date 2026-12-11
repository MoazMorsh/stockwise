"""Operational OLTP database: schema + synthetic seed data (fictional)."""
import os, sqlite3, datetime as dt
import numpy as np

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE Categories(category_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
CREATE TABLE Suppliers(supplier_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
  lead_time_days INTEGER NOT NULL CHECK(lead_time_days>0));
CREATE TABLE Stores(store_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, city TEXT NOT NULL);
CREATE TABLE Products(product_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
  category_id INTEGER NOT NULL REFERENCES Categories(category_id),
  supplier_id INTEGER NOT NULL REFERENCES Suppliers(supplier_id),
  unit_cost REAL NOT NULL CHECK(unit_cost>0), unit_price REAL NOT NULL CHECK(unit_price>=unit_cost),
  safety_stock INTEGER NOT NULL DEFAULT 0 CHECK(safety_stock>=0));
CREATE TABLE Inventory(store_id INTEGER NOT NULL REFERENCES Stores(store_id),
  product_id INTEGER NOT NULL REFERENCES Products(product_id),
  quantity INTEGER NOT NULL CHECK(quantity>=0), PRIMARY KEY(store_id,product_id));
CREATE TABLE Sales(sale_id INTEGER PRIMARY KEY, store_id INTEGER NOT NULL REFERENCES Stores(store_id),
  sale_date TEXT NOT NULL);
CREATE TABLE SaleItems(sale_id INTEGER NOT NULL REFERENCES Sales(sale_id),
  product_id INTEGER NOT NULL REFERENCES Products(product_id),
  quantity INTEGER NOT NULL CHECK(quantity>0), unit_price REAL NOT NULL, PRIMARY KEY(sale_id,product_id));
CREATE TABLE PurchaseOrders(po_id INTEGER PRIMARY KEY, supplier_id INTEGER NOT NULL REFERENCES Suppliers(supplier_id),
  order_date TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN('Open','Received','Cancelled')));
CREATE TABLE PurchaseOrderItems(po_id INTEGER NOT NULL REFERENCES PurchaseOrders(po_id),
  product_id INTEGER NOT NULL REFERENCES Products(product_id),
  quantity INTEGER NOT NULL CHECK(quantity>0), unit_cost REAL NOT NULL, PRIMARY KEY(po_id,product_id));
"""
NAMES = ["Sparkling Water 1L","Orange Juice 1L","Cola 330ml","Green Tea Bottle","Energy Drink","Cold Coffee",
 "Potato Chips","Salted Peanuts","Chocolate Bar","Oat Cookies","Granola Bars","Popcorn Pack",
 "Dish Soap","Laundry Powder","Paper Towels","Trash Bags","Glass Cleaner","Sponges 6pk",
 "Shampoo 400ml","Toothpaste","Hand Wash","Body Lotion","Deodorant","Face Wipes"]
CATS = ["Beverages", "Snacks", "Household", "Personal Care"]
SUPS = [("FreshSource Ltd", 3), ("NorthStar Wholesale", 7), ("Global Supply Co", 12)]
STORES = [("Downtown Store", "Metro City"), ("Riverside Store", "Metro City"), ("Airport Mall Store", "Metro City")]
STORE_MULT = [1.3, 1.0, 0.7]

def build(path, seed=42, days=100, end=None):
    """Create a fresh operational DB filled with SYNTHETIC data."""
    if os.path.exists(path): os.remove(path)
    end = end or dt.date(2026, 12, 10)
    rng = np.random.default_rng(seed)
    c = sqlite3.connect(path); c.executescript(SCHEMA)
    c.executemany("INSERT INTO Categories(name) VALUES(?)", [(x,) for x in CATS])
    c.executemany("INSERT INTO Suppliers(name,lead_time_days) VALUES(?,?)", SUPS)
    c.executemany("INSERT INTO Stores(name,city) VALUES(?,?)", STORES)
    base = {}
    for k, n in enumerate(NAMES, 1):
        cost = round(float(rng.uniform(2, 30)), 2)
        c.execute("INSERT INTO Products VALUES(?,?,?,?,?,?,?)", (k, n, k % 4 + 1, k % 3 + 1, cost,
                  round(cost * float(rng.uniform(1.3, 1.6)), 2), int(rng.integers(10, 40))))
        base[k] = float(rng.uniform(1, 9))
    for s, m in enumerate(STORE_MULT, 1):
        for k, b in base.items():
            c.execute("INSERT INTO Inventory VALUES(?,?,?)", (s, k, int(b * m * rng.uniform(2, 30))))
    sid = 0
    for d in range(days):
        day = end - dt.timedelta(days=days - 1 - d)
        wk = 1.25 if day.weekday() >= 4 else 1.0
        for s, m in enumerate(STORE_MULT, 1):
            items = [(k, int(rng.poisson(b * m * wk))) for k, b in base.items()]
            items = [(k, q) for k, q in items if q > 0]
            sid += 1
            c.execute("INSERT INTO Sales VALUES(?,?,?)", (sid, s, day.isoformat()))
            c.executemany("INSERT INTO SaleItems SELECT ?,product_id,?,unit_price FROM Products WHERE product_id=?",
                          [(sid, q, k) for k, q in items])
    for po in range(1, 4):
        c.execute("INSERT INTO PurchaseOrders VALUES(?,?,?,?)", (po, po, (end - dt.timedelta(days=po * 5)).isoformat(),
                  "Open" if po == 1 else "Received"))
        c.execute("INSERT INTO PurchaseOrderItems SELECT ?,product_id,50,unit_cost FROM Products WHERE product_id=?", (po, po))
    c.commit(); c.close()
