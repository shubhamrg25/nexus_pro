"""
NEXUS PRO — Production Database Layer
SQLite with full schema: users, products, customers, bills, bill_items,
inventory, accounts, campaigns, branches, staff
"""
import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "nexus.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()

    # ── USERS (Staff / Admins) ─────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL,
        email       TEXT UNIQUE NOT NULL,
        password    TEXT NOT NULL,
        role        TEXT DEFAULT 'cashier',   -- superadmin|admin|manager|cashier
        branch_id   INTEGER,
        is_active   INTEGER DEFAULT 1,
        created_at  TEXT DEFAULT (datetime('now')),
        last_login  TEXT
    )""")

    # ── BRANCHES ──────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS branches (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL,
        type        TEXT DEFAULT 'shop',      -- shop|restaurant|mall|cafe
        city        TEXT,
        country     TEXT DEFAULT 'India',
        address     TEXT,
        phone       TEXT,
        email       TEXT,
        currency    TEXT DEFAULT 'INR',
        tax_rate    REAL DEFAULT 18.0,
        gst_number  TEXT,
        is_active   INTEGER DEFAULT 1,
        created_at  TEXT DEFAULT (datetime('now'))
    )""")

    # ── PRODUCTS ──────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS products (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        barcode     TEXT UNIQUE NOT NULL,
        name        TEXT NOT NULL,
        category    TEXT DEFAULT 'General',
        unit        TEXT DEFAULT 'Pcs',
        price       REAL NOT NULL DEFAULT 0,
        cost        REAL DEFAULT 0,
        tax_pct     REAL DEFAULT 18.0,
        stock       INTEGER DEFAULT 0,
        reorder_at  INTEGER DEFAULT 10,
        branch_id   INTEGER,
        is_active   INTEGER DEFAULT 1,
        emoji       TEXT DEFAULT '📦',
        created_at  TEXT DEFAULT (datetime('now')),
        updated_at  TEXT DEFAULT (datetime('now'))
    )""")

    # ── CUSTOMERS ─────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS customers (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        name            TEXT NOT NULL,
        phone           TEXT UNIQUE,
        email           TEXT,
        address         TEXT,
        loyalty_points  INTEGER DEFAULT 0,
        tier            TEXT DEFAULT 'Bronze',  -- Bronze|Silver|Gold|Diamond
        total_spent     REAL DEFAULT 0,
        visit_count     INTEGER DEFAULT 0,
        dob             TEXT,
        branch_id       INTEGER,
        is_active       INTEGER DEFAULT 1,
        created_at      TEXT DEFAULT (datetime('now'))
    )""")

    # ── BILLS (Invoices) ──────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS bills (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        invoice_no      TEXT UNIQUE NOT NULL,
        customer_id     INTEGER,
        branch_id       INTEGER NOT NULL,
        cashier_id      INTEGER,
        subtotal        REAL DEFAULT 0,
        tax_amount      REAL DEFAULT 0,
        discount_pct    REAL DEFAULT 0,
        discount_amount REAL DEFAULT 0,
        total           REAL DEFAULT 0,
        paid_amount     REAL DEFAULT 0,
        change_amount   REAL DEFAULT 0,
        payment_mode    TEXT DEFAULT 'Cash',   -- Cash|UPI|Card|Credit
        status          TEXT DEFAULT 'paid',   -- paid|pending|refunded|cancelled
        notes           TEXT,
        created_at      TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(customer_id) REFERENCES customers(id),
        FOREIGN KEY(branch_id) REFERENCES branches(id)
    )""")

    # ── BILL ITEMS ────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS bill_items (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        bill_id     INTEGER NOT NULL,
        product_id  INTEGER NOT NULL,
        product_name TEXT NOT NULL,
        barcode     TEXT,
        qty         INTEGER NOT NULL DEFAULT 1,
        unit_price  REAL NOT NULL,
        tax_pct     REAL DEFAULT 0,
        tax_amount  REAL DEFAULT 0,
        line_total  REAL NOT NULL,
        FOREIGN KEY(bill_id) REFERENCES bills(id) ON DELETE CASCADE,
        FOREIGN KEY(product_id) REFERENCES products(id)
    )""")

    # ── ACCOUNTS (Ledger) ─────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS accounts (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        branch_id   INTEGER NOT NULL,
        description TEXT NOT NULL,
        category    TEXT DEFAULT 'Income',  -- Income|Expense|Purchase|Transfer
        type        TEXT DEFAULT 'credit',  -- credit|debit
        amount      REAL NOT NULL,
        balance     REAL DEFAULT 0,
        ref_id      TEXT,                   -- bill invoice_no or PO number
        created_by  INTEGER,
        created_at  TEXT DEFAULT (datetime('now'))
    )""")

    # ── INVENTORY LOG ─────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS inventory_log (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        product_id  INTEGER NOT NULL,
        branch_id   INTEGER,
        change_qty  INTEGER NOT NULL,
        reason      TEXT DEFAULT 'sale',   -- sale|restock|return|adjustment
        ref_id      TEXT,
        created_at  TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(product_id) REFERENCES products(id)
    )""")

    # ── CAMPAIGNS ─────────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS campaigns (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        name        TEXT NOT NULL,
        type        TEXT DEFAULT 'Email',   -- Email|SMS|WhatsApp|Push
        segment     TEXT DEFAULT 'All',
        message     TEXT,
        status      TEXT DEFAULT 'draft',  -- draft|scheduled|live|active|paused|completed
        reach       INTEGER DEFAULT 0,
        opens       INTEGER DEFAULT 0,
        clicks      INTEGER DEFAULT 0,
        conversions INTEGER DEFAULT 0,
        revenue     REAL DEFAULT 0,
        scheduled_at TEXT,
        ends_at     TEXT,
        branch_id   INTEGER,
        created_by  INTEGER,
        created_at  TEXT DEFAULT (datetime('now'))
    )""")

    # ── LOYALTY TRANSACTIONS ──────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS loyalty_txn (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        customer_id INTEGER NOT NULL,
        bill_id     INTEGER,
        points      INTEGER NOT NULL,
        type        TEXT DEFAULT 'earn',  -- earn|redeem|bonus|expire
        description TEXT,
        created_at  TEXT DEFAULT (datetime('now')),
        FOREIGN KEY(customer_id) REFERENCES customers(id)
    )""")

    # ── AUTOMATIONS ───────────────────────────────────────────────
    c.execute("""
    CREATE TABLE IF NOT EXISTS automations (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        trigger_event TEXT NOT NULL,
        action_desc   TEXT NOT NULL,
        channel       TEXT DEFAULT 'Email',
        template      TEXT,
        status        TEXT DEFAULT 'active',  -- active|paused
        fired_count   INTEGER DEFAULT 0,
        branch_id     INTEGER,
        created_at    TEXT DEFAULT (datetime('now'))
    )""")

    conn.commit()
    conn.close()
    print("✅ Database schema initialized")


def seed_db():
    """Seed with realistic demo data"""
    conn = get_db()
    c = conn.cursor()

    # Check if already seeded
    if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0:
        conn.close()
        return

    from werkzeug.security import generate_password_hash

    # Branches
    branches = [
        ("Main Store — Mumbai",   "shop",       "Mumbai",    "India",  "GST27ABCDE1234F1Z5"),
        ("Delhi NCR Outlet",      "shop",       "New Delhi", "India",  "GST07XYZAB5678G2Y3"),
        ("Bengaluru Food Court",  "restaurant", "Bengaluru", "India",  "GST29PQRST9012H3W1"),
        ("Dubai Mall Branch",     "mall",       "Dubai",     "UAE",    None),
        ("London Café",           "cafe",       "London",    "UK",     None),
    ]
    for b in branches:
        c.execute("INSERT INTO branches (name,type,city,country,gst_number) VALUES (?,?,?,?,?)", b)

    # Users
    users = [
        ("Super Admin",    "admin@nexuspro.io",    generate_password_hash("Admin@123"),   "superadmin", 1),
        ("Rahul Sharma",   "rahul@nexuspro.io",    generate_password_hash("Manager@123"), "manager",    1),
        ("Priya Cashier",  "priya@nexuspro.io",    generate_password_hash("Cash@123"),    "cashier",    1),
        ("Delhi Manager",  "delhi@nexuspro.io",    generate_password_hash("Manager@123"), "manager",    2),
    ]
    for u in users:
        c.execute("INSERT INTO users (name,email,password,role,branch_id) VALUES (?,?,?,?,?)", u)

    # Products (real Indian retail barcodes)
    products = [
        ("8901030861054","Basmati Rice 5kg",   "Grocery",  "Bag",  485,  310, 5,  142, 30,  1, "🌾"),
        ("8901526101214","Amul Butter 500g",   "Dairy",    "Pkt",  280,  190, 5,   87, 20,  1, "🧈"),
        ("8901058851468","Britannia Biscuits", "Bakery",   "Pkt",   40,   22, 12, 300, 50,  1, "🍪"),
        ("5000159484695","Cadbury Dairy Milk", "Confect.", "Bar",   85,   55, 18, 200, 40,  1, "🍫"),
        ("8906026910012","Haldirams Namkeen",  "Snacks",   "Bag",   99,   62, 12, 160, 30,  1, "🥨"),
        ("8901030910012","Tata Tea Premium",   "Beverage", "Box",  175,  110, 5,   95, 20,  1, "🍵"),
        ("8901072015420","Colgate Toothpaste", "Personal", "Tube",  95,   58, 18, 120, 25,  1, "🪥"),
        ("8906016900015","Maggi Noodles 12pk", "Instant",  "Pack", 155,   98, 18, 250, 50,  1, "🍜"),
        ("8901030862570","Surf Excel 1kg",     "HomeCare", "Kg",   340,  210, 18,  70, 15,  1, "🧺"),
        ("8901030849052","Parle-G Biscuits",   "Bakery",   "Pkt",   15,    8, 12, 500, 100, 1, "🍘"),
        ("8902030869012","Pepsi 2L Bottle",    "Beverage", "Btl",   80,   48, 18, 180, 36,  1, "🥤"),
        ("8901030845123","Lays Classic Chips", "Snacks",   "Pkt",   40,   24, 18, 220, 44,  1, "🥔"),
        ("8901499400029","Dettol Soap 75g",    "Personal", "Bar",   42,   26, 18, 340, 60,  1, "🧼"),
        ("8906082490018","Bournvita 500g",     "Beverage", "Jar",  285,  178, 18,  64, 15,  1, "☕"),
        ("8901030815346","Aashirvaad Atta 5kg","Grocery",  "Bag",  265,  168, 5,  110, 25,  1, "🌾"),
    ]
    for p in products:
        c.execute("""INSERT INTO products
            (barcode,name,category,unit,price,cost,tax_pct,stock,reorder_at,branch_id,emoji)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""", p)

    # Customers
    customers = [
        ("Rajesh Kumar",   "9876543210","rajesh@email.com",  2840, "Gold",    28400, 47, "1985-06-15"),
        ("Priya Sharma",   "8765432109","priya@email.com",   1240, "Silver",  12400, 28, "1992-03-22"),
        ("Mohammed Ali",   "7654321098","mali@email.com",    5600, "Diamond", 56000, 89, "1978-11-08"),
        ("Ananya Singh",   "9543210987","ananya@email.com",   890, "Bronze",   8900, 15, "1998-07-30"),
        ("Suresh Patel",   "8432109876","suresh@email.com",  3200, "Gold",    32000, 52, "1980-01-14"),
        ("Meera Joshi",    "9321098765","meera@email.com",    480, "Bronze",   4800, 11, "1995-09-05"),
        ("Arjun Reddy",    "8210987654","arjun@email.com",   1890, "Silver",  18900, 34, "1990-04-18"),
        ("Sunita Devi",    "7109876543","sunita@email.com",  4200, "Gold",    42000, 67, "1975-12-25"),
    ]
    for cust in customers:
        tier = cust[3]
        # Recalculate tier
        if cust[5] >= 50000: tier = "Diamond"
        elif cust[5] >= 20000: tier = "Gold"
        elif cust[5] >= 5000: tier = "Silver"
        else: tier = "Bronze"
        c.execute("""INSERT INTO customers
            (name,phone,email,loyalty_points,tier,total_spent,visit_count,dob,branch_id)
            VALUES (?,?,?,?,?,?,?,?,1)""",
            (cust[0],cust[1],cust[2],cust[3],tier,cust[5],cust[6],cust[7]))

    # Bills (last 7 days)
    bills_data = [
        ("INV-2026-0891", 1, 1, 1, 1748, 234, 0, 1982, "UPI",  "paid"),
        ("INV-2026-0890", None,1,1,  318,  46, 0,  364, "Cash", "paid"),
        ("INV-2026-0889", 2, 1, 1, 2654, 355, 5, 2965, "Card", "paid"),
        ("INV-2026-0888", 3, 1, 1,  598,  78, 0,  676, "Credit","pending"),
        ("INV-2026-0887", None,1,1,  162,  18, 0,  180, "UPI",  "paid"),
        ("INV-2026-0886", 5, 1, 1, 3982, 540, 0, 4522, "Card", "paid"),
        ("INV-2026-0885", None,1,1,  236,  30,10,  238, "Cash", "refunded"),
        ("INV-2026-0884", 4, 1, 1,  825, 110, 0,  935, "UPI",  "paid"),
        ("INV-2026-0883", 1, 1, 1, 1240, 165, 0, 1405, "Card", "paid"),
        ("INV-2026-0882", 6, 1, 1,  445,  60, 0,  505, "Cash", "paid"),
    ]
    for b in bills_data:
        c.execute("""INSERT INTO bills
            (invoice_no,customer_id,branch_id,cashier_id,subtotal,tax_amount,discount_pct,total,payment_mode,status)
            VALUES (?,?,?,?,?,?,?,?,?,?)""", b)

    # Accounts ledger
    ledger = [
        (1,"Sales Revenue",         "Income",   "credit", 28470, 284700),
        (1,"Supplier Payment-Rice", "Purchase", "debit",  12400, 272300),
        (1,"Sales Revenue",         "Income",   "credit", 31280, 303580),
        (1,"Staff Salaries",        "Expense",  "debit",  18000, 285580),
        (1,"Electricity Bill",      "Expense",  "debit",   4200, 281380),
        (1,"Sales Revenue",         "Income",   "credit", 24180, 305560),
        (1,"Inventory Restock",     "Purchase", "debit",   8900, 296660),
        (1,"Sales Revenue",         "Income",   "credit", 35800, 332460),
        (1,"GST Payment Q3",        "Expense",  "debit",  14820, 317640),
        (1,"Rent Payment",          "Expense",  "debit",  22000, 295640),
    ]
    for l in ledger:
        c.execute("INSERT INTO accounts (branch_id,description,category,type,amount,balance) VALUES (?,?,?,?,?,?)", l)

    # Campaigns
    camps = [
        ("Holi Festival Bonanza",  "Email+SMS","All Customers",  "live",    2840,68,34,12,48200),
        ("Weekend Flash Sale",     "WhatsApp", "Gold & Diamond", "live",    1240,82,51,18,22400),
        ("Loyalty Points 3X",      "Push",     "All Customers",  "scheduled",5600,0, 0, 0, 0   ),
        ("New Member Welcome",     "Email",    "New Members",    "active",   890,74,42,28, 8900),
        ("Win-back Inactive",      "SMS+Email","Inactive 30d",   "draft",    340,0, 0, 0, 0    ),
    ]
    for camp in camps:
        c.execute("""INSERT INTO campaigns
            (name,type,segment,status,reach,opens,clicks,conversions,revenue)
            VALUES (?,?,?,?,?,?,?,?,?)""", camp)

    # Automations
    autos = [
        ("New Member Signup",  "Welcome Email + 50 Bonus Points", "Email",    "active", 284),
        ("Birthday (3 days)",  "Birthday 20% Coupon via SMS",     "SMS",      "active",  47),
        ("Inactive 30 days",   "Win-back SMS + 100 points",       "SMS+Email","active", 128),
        ("Purchase > ₹5000",   "Gold Tier Upgrade Notification",  "Push",     "active",  34),
        ("Cart Abandoned",     "Reminder WhatsApp after 2hrs",    "WhatsApp", "paused",   0),
        ("Loyalty Redemption", "Thank-you Email + Next Offer",    "Email",    "active", 156),
    ]
    for a in autos:
        c.execute("INSERT INTO automations (trigger_event,action_desc,channel,status,fired_count,branch_id) VALUES (?,?,?,?,?,1)", a)

    conn.commit()
    conn.close()
    print("✅ Database seeded with demo data")


if __name__ == "__main__":
    init_db()
    seed_db()
