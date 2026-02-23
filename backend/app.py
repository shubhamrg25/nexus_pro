"""
NEXUS PRO — Production REST API
Flask backend with JWT auth, SQLite, full CRUD for all modules
"""
import os, json, datetime, functools
from flask import Flask, request, jsonify, send_from_directory
import jwt
from werkzeug.security import generate_password_hash, check_password_hash
from database import get_db, init_db, seed_db

app = Flask(__name__, static_folder="../frontend/dist", static_url_path="/")

SECRET_KEY = os.environ.get("NEXUS_SECRET", "nexus-pro-secret-change-in-production-2026")
JWT_EXPIRY_HOURS = 12


# ─── HELPERS ──────────────────────────────────────────────────────

def make_token(user_id, role, branch_id):
    payload = {
        "sub": user_id,
        "role": role,
        "branch": branch_id,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=JWT_EXPIRY_HOURS),
        "iat": datetime.datetime.utcnow(),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm="HS256")


def require_auth(roles=None):
    """JWT auth decorator. roles=None means any authenticated user."""
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            auth = request.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                return jsonify({"error": "Missing token"}), 401
            try:
                payload = jwt.decode(auth[7:], SECRET_KEY, algorithms=["HS256"])
                if roles and payload.get("role") not in roles:
                    return jsonify({"error": "Insufficient permissions"}), 403
                request.user = payload
            except jwt.ExpiredSignatureError:
                return jsonify({"error": "Token expired"}), 401
            except Exception:
                return jsonify({"error": "Invalid token"}), 401
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def rows_to_list(rows):
    return [dict(r) for r in rows]


def next_invoice_no(conn):
    c = conn.cursor()
    year = datetime.datetime.now().year
    row = c.execute(
        "SELECT COUNT(*) as cnt FROM bills WHERE invoice_no LIKE ?",
        (f"INV-{year}-%",)
    ).fetchone()
    seq = (row["cnt"] or 0) + 1
    return f"INV-{year}-{seq:04d}"


def update_customer_tier(conn, customer_id):
    c = conn.cursor()
    row = c.execute("SELECT total_spent FROM customers WHERE id=?", (customer_id,)).fetchone()
    if not row: return
    spent = row["total_spent"]
    if spent >= 50000: tier = "Diamond"
    elif spent >= 20000: tier = "Gold"
    elif spent >= 5000: tier = "Silver"
    else: tier = "Bronze"
    c.execute("UPDATE customers SET tier=? WHERE id=?", (tier, customer_id))


def add_account_entry(conn, branch_id, desc, category, txn_type, amount, ref_id=None, user_id=None):
    c = conn.cursor()
    last = c.execute(
        "SELECT balance FROM accounts WHERE branch_id=? ORDER BY id DESC LIMIT 1",
        (branch_id,)
    ).fetchone()
    prev_balance = last["balance"] if last else 0
    if txn_type == "credit":
        balance = prev_balance + amount
    else:
        balance = prev_balance - amount
    c.execute("""INSERT INTO accounts
        (branch_id,description,category,type,amount,balance,ref_id,created_by)
        VALUES (?,?,?,?,?,?,?,?)""",
        (branch_id, desc, category, txn_type, amount, balance, ref_id, user_id))


# ─── AUTH ROUTES ──────────────────────────────────────────────────

@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password", "")

    conn = get_db()
    user = conn.execute(
        "SELECT * FROM users WHERE LOWER(email)=? AND is_active=1", (email,)
    ).fetchone()

    if not user or not check_password_hash(user["password"], password):
        conn.close()
        return jsonify({"error": "Invalid credentials"}), 401

    conn.execute("UPDATE users SET last_login=datetime('now') WHERE id=?", (user["id"],))
    conn.commit()

    branch = None
    if user["branch_id"]:
        b = conn.execute("SELECT * FROM branches WHERE id=?", (user["branch_id"],)).fetchone()
        branch = dict(b) if b else None

    conn.close()
    token = make_token(user["id"], user["role"], user["branch_id"])
    return jsonify({
        "token": token,
        "user": {
            "id": user["id"],
            "name": user["name"],
            "email": user["email"],
            "role": user["role"],
            "branch_id": user["branch_id"],
            "branch": branch,
        }
    })


@app.route("/api/auth/me", methods=["GET"])
@require_auth()
def me():
    conn = get_db()
    user = conn.execute(
        "SELECT id,name,email,role,branch_id,created_at,last_login FROM users WHERE id=?",
        (request.user["sub"],)
    ).fetchone()
    conn.close()
    return jsonify(dict(user))


@app.route("/api/auth/change-password", methods=["POST"])
@require_auth()
def change_password():
    data = request.get_json()
    old_pw = data.get("old_password", "")
    new_pw = data.get("new_password", "")
    if len(new_pw) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (request.user["sub"],)).fetchone()
    if not check_password_hash(user["password"], old_pw):
        conn.close()
        return jsonify({"error": "Current password incorrect"}), 400
    conn.execute("UPDATE users SET password=? WHERE id=?",
                 (generate_password_hash(new_pw), request.user["sub"]))
    conn.commit()
    conn.close()
    return jsonify({"message": "Password changed"})


# ─── DASHBOARD ────────────────────────────────────────────────────

@app.route("/api/dashboard", methods=["GET"])
@require_auth()
def dashboard():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    conn = get_db()
    c = conn.cursor()
    today = datetime.date.today().isoformat()
    week_ago = (datetime.date.today() - datetime.timedelta(days=7)).isoformat()

    # Today's revenue
    today_rev = c.execute("""
        SELECT COALESCE(SUM(total),0) as rev, COUNT(*) as bills
        FROM bills WHERE DATE(created_at)=? AND branch_id=? AND status='paid'
    """, (today, branch_id)).fetchone()

    # Yesterday revenue
    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    yest_rev = c.execute("""
        SELECT COALESCE(SUM(total),0) as rev FROM bills
        WHERE DATE(created_at)=? AND branch_id=? AND status='paid'
    """, (yesterday, branch_id)).fetchone()

    # Customers served today
    custs_today = c.execute("""
        SELECT COUNT(DISTINCT COALESCE(customer_id,-id)) as cnt
        FROM bills WHERE DATE(created_at)=? AND branch_id=?
    """, (today, branch_id)).fetchone()

    # Weekly revenue chart
    weekly = []
    for i in range(6, -1, -1):
        d = (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
        row = c.execute("""
            SELECT COALESCE(SUM(total),0) as rev, DATE(created_at) as day
            FROM bills WHERE DATE(created_at)=? AND branch_id=? AND status='paid'
        """, (d, branch_id)).fetchone()
        weekly.append({"date": d, "revenue": round(row["rev"], 2)})

    # Recent bills
    recent_bills = rows_to_list(c.execute("""
        SELECT b.invoice_no, b.total, b.payment_mode, b.status,
               COALESCE(cu.name,'Walk-in') as customer_name, b.created_at
        FROM bills b LEFT JOIN customers cu ON b.customer_id=cu.id
        WHERE b.branch_id=?
        ORDER BY b.id DESC LIMIT 8
    """, (branch_id,)).fetchall())

    # Payment mode split today
    pay_split = rows_to_list(c.execute("""
        SELECT payment_mode, COUNT(*) as cnt, COALESCE(SUM(total),0) as amount
        FROM bills WHERE DATE(created_at)=? AND branch_id=? AND status='paid'
        GROUP BY payment_mode
    """, (today, branch_id)).fetchall())

    # Top products today
    top_products = rows_to_list(c.execute("""
        SELECT p.name, p.emoji, SUM(bi.qty) as qty_sold, SUM(bi.line_total) as revenue
        FROM bill_items bi
        JOIN bills b ON bi.bill_id=b.id
        JOIN products p ON bi.product_id=p.id
        WHERE DATE(b.created_at)=? AND b.branch_id=?
        GROUP BY bi.product_id ORDER BY qty_sold DESC LIMIT 5
    """, (today, branch_id)).fetchall())

    # Low stock
    low_stock = rows_to_list(c.execute("""
        SELECT id,name,emoji,stock,reorder_at FROM products
        WHERE branch_id=? AND stock<=reorder_at AND is_active=1
        ORDER BY stock ASC LIMIT 5
    """, (branch_id,)).fetchall())

    # Account balance
    acct = c.execute("""
        SELECT balance FROM accounts WHERE branch_id=? ORDER BY id DESC LIMIT 1
    """, (branch_id,)).fetchone()

    today_rev_val = round(today_rev["rev"], 2)
    yest_rev_val = round(yest_rev["rev"], 2)
    rev_change = round(((today_rev_val - yest_rev_val) / max(yest_rev_val, 1)) * 100, 1)

    conn.close()
    return jsonify({
        "today_revenue": today_rev_val,
        "today_bills": today_rev["bills"],
        "revenue_change_pct": rev_change,
        "customers_served": custs_today["cnt"],
        "avg_bill": round(today_rev_val / max(today_rev["bills"], 1), 2),
        "account_balance": round(acct["balance"] if acct else 0, 2),
        "weekly_revenue": weekly,
        "recent_bills": recent_bills,
        "payment_split": pay_split,
        "top_products": top_products,
        "low_stock": low_stock,
    })


# ─── PRODUCTS ─────────────────────────────────────────────────────

@app.route("/api/products", methods=["GET"])
@require_auth()
def get_products():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    q = request.args.get("q", "")
    conn = get_db()
    if q:
        rows = conn.execute("""
            SELECT * FROM products
            WHERE branch_id=? AND is_active=1
            AND (name LIKE ? OR barcode LIKE ? OR category LIKE ?)
            ORDER BY name
        """, (branch_id, f"%{q}%", f"%{q}%", f"%{q}%")).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM products WHERE branch_id=? AND is_active=1 ORDER BY name",
            (branch_id,)
        ).fetchall()
    conn.close()
    return jsonify(rows_to_list(rows))


@app.route("/api/products/barcode/<barcode>", methods=["GET"])
@require_auth()
def get_by_barcode(barcode):
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM products WHERE barcode=? AND branch_id=? AND is_active=1",
        (barcode, branch_id)
    ).fetchone()
    conn.close()
    if not row:
        return jsonify({"error": "Product not found"}), 404
    return jsonify(dict(row))


@app.route("/api/products", methods=["POST"])
@require_auth(roles=["superadmin", "admin", "manager"])
def create_product():
    d = request.get_json()
    required = ["barcode", "name", "price"]
    for f in required:
        if not d.get(f):
            return jsonify({"error": f"{f} is required"}), 400
    conn = get_db()
    try:
        conn.execute("""INSERT INTO products
            (barcode,name,category,unit,price,cost,tax_pct,stock,reorder_at,branch_id,emoji)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""", (
            d["barcode"], d["name"], d.get("category", "General"),
            d.get("unit", "Pcs"), d["price"], d.get("cost", 0),
            d.get("tax_pct", 18), d.get("stock", 0), d.get("reorder_at", 10),
            d.get("branch_id", request.user.get("branch")), d.get("emoji", "📦")
        ))
        conn.commit()
        pid = conn.execute("SELECT last_insert_rowid() as id").fetchone()["id"]
        product = dict(conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone())
        conn.close()
        return jsonify(product), 201
    except Exception as e:
        conn.close()
        return jsonify({"error": str(e)}), 400


@app.route("/api/products/<int:pid>", methods=["PUT"])
@require_auth(roles=["superadmin", "admin", "manager"])
def update_product(pid):
    d = request.get_json()
    conn = get_db()
    fields = []
    vals = []
    for f in ["name","category","unit","price","cost","tax_pct","stock","reorder_at","emoji"]:
        if f in d:
            fields.append(f"{f}=?")
            vals.append(d[f])
    if not fields:
        conn.close()
        return jsonify({"error": "No fields to update"}), 400
    fields.append("updated_at=datetime('now')")
    vals.append(pid)
    conn.execute(f"UPDATE products SET {','.join(fields)} WHERE id=?", vals)
    conn.commit()
    product = dict(conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone())
    conn.close()
    return jsonify(product)


@app.route("/api/products/<int:pid>", methods=["DELETE"])
@require_auth(roles=["superadmin", "admin"])
def delete_product(pid):
    conn = get_db()
    conn.execute("UPDATE products SET is_active=0 WHERE id=?", (pid,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Product deactivated"})


# ─── BILLING / POS ────────────────────────────────────────────────

@app.route("/api/bills", methods=["GET"])
@require_auth()
def get_bills():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    status = request.args.get("status")
    q = request.args.get("q", "")
    limit = int(request.args.get("limit", 50))
    offset = int(request.args.get("offset", 0))

    wheres = ["b.branch_id=?"]
    params = [branch_id]
    if status:
        wheres.append("b.status=?")
        params.append(status)
    if q:
        wheres.append("(b.invoice_no LIKE ? OR cu.name LIKE ?)")
        params += [f"%{q}%", f"%{q}%"]

    conn = get_db()
    sql = f"""
        SELECT b.*, COALESCE(cu.name,'Walk-in') as customer_name,
               u.name as cashier_name
        FROM bills b
        LEFT JOIN customers cu ON b.customer_id=cu.id
        LEFT JOIN users u ON b.cashier_id=u.id
        WHERE {' AND '.join(wheres)}
        ORDER BY b.id DESC LIMIT ? OFFSET ?
    """
    params += [limit, offset]
    rows = rows_to_list(conn.execute(sql, params).fetchall())
    total = conn.execute(f"SELECT COUNT(*) as cnt FROM bills b LEFT JOIN customers cu ON b.customer_id=cu.id WHERE {' AND '.join(wheres)}", params[:-2]).fetchone()["cnt"]
    conn.close()
    return jsonify({"bills": rows, "total": total, "limit": limit, "offset": offset})


@app.route("/api/bills/<int:bid>", methods=["GET"])
@require_auth()
def get_bill(bid):
    conn = get_db()
    bill = conn.execute("""
        SELECT b.*, COALESCE(cu.name,'Walk-in') as customer_name,
               cu.phone as customer_phone, u.name as cashier_name,
               br.name as branch_name, br.gst_number
        FROM bills b
        LEFT JOIN customers cu ON b.customer_id=cu.id
        LEFT JOIN users u ON b.cashier_id=u.id
        LEFT JOIN branches br ON b.branch_id=br.id
        WHERE b.id=?
    """, (bid,)).fetchone()
    if not bill:
        conn.close()
        return jsonify({"error": "Bill not found"}), 404
    items = rows_to_list(conn.execute(
        "SELECT * FROM bill_items WHERE bill_id=?", (bid,)
    ).fetchall())
    conn.close()
    result = dict(bill)
    result["items"] = items
    return jsonify(result)


@app.route("/api/bills", methods=["POST"])
@require_auth()
def create_bill():
    """Create a new bill with items. Updates stock and accounts automatically."""
    d = request.get_json()
    items = d.get("items", [])
    if not items:
        return jsonify({"error": "Bill must have at least one item"}), 400

    branch_id = d.get("branch_id", request.user.get("branch"))
    customer_id = d.get("customer_id")
    payment_mode = d.get("payment_mode", "Cash")
    discount_pct = float(d.get("discount_pct", 0))
    cashier_id = request.user["sub"]

    conn = get_db()
    c = conn.cursor()

    # Calculate totals
    subtotal = 0
    tax_total = 0
    processed_items = []

    for item in items:
        pid = item.get("product_id")
        qty = int(item.get("qty", 1))
        product = c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        if not product:
            conn.close()
            return jsonify({"error": f"Product {pid} not found"}), 400
        if product["stock"] < qty:
            conn.close()
            return jsonify({"error": f"Insufficient stock for {product['name']}: {product['stock']} available"}), 400

        unit_price = float(item.get("unit_price", product["price"]))
        tax_pct = float(product["tax_pct"])
        tax_amt = round(unit_price * qty * tax_pct / 100, 2)
        line_total = round(unit_price * qty + tax_amt, 2)

        subtotal += unit_price * qty
        tax_total += tax_amt
        processed_items.append({
            "product_id": pid,
            "product_name": product["name"],
            "barcode": product["barcode"],
            "qty": qty,
            "unit_price": unit_price,
            "tax_pct": tax_pct,
            "tax_amount": tax_amt,
            "line_total": line_total,
        })

    subtotal = round(subtotal, 2)
    tax_total = round(tax_total, 2)
    discount_amount = round(subtotal * discount_pct / 100, 2)
    total = round(subtotal + tax_total - discount_amount, 2)
    paid_amount = float(d.get("paid_amount", total))
    change_amount = round(max(0, paid_amount - total), 2)

    invoice_no = next_invoice_no(conn)

    # Insert bill
    c.execute("""INSERT INTO bills
        (invoice_no,customer_id,branch_id,cashier_id,subtotal,tax_amount,
         discount_pct,discount_amount,total,paid_amount,change_amount,payment_mode,status,notes)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
        invoice_no, customer_id, branch_id, cashier_id,
        subtotal, tax_total, discount_pct, discount_amount,
        total, paid_amount, change_amount, payment_mode,
        d.get("status", "paid"), d.get("notes", "")
    ))
    bill_id = c.lastrowid

    # Insert items + update stock
    for item in processed_items:
        c.execute("""INSERT INTO bill_items
            (bill_id,product_id,product_name,barcode,qty,unit_price,tax_pct,tax_amount,line_total)
            VALUES (?,?,?,?,?,?,?,?,?)""", (
            bill_id, item["product_id"], item["product_name"], item["barcode"],
            item["qty"], item["unit_price"], item["tax_pct"], item["tax_amount"], item["line_total"]
        ))
        c.execute("UPDATE products SET stock=stock-?, updated_at=datetime('now') WHERE id=?",
                  (item["qty"], item["product_id"]))
        c.execute("""INSERT INTO inventory_log
            (product_id,branch_id,change_qty,reason,ref_id)
            VALUES (?,?,?,?,?)""",
            (item["product_id"], branch_id, -item["qty"], "sale", invoice_no))

    # Update customer stats & loyalty
    if customer_id:
        loyalty_pts = int(total // 10)  # 1 point per ₹10
        c.execute("""UPDATE customers SET
            total_spent=total_spent+?,
            visit_count=visit_count+1,
            loyalty_points=loyalty_points+?
            WHERE id=?""", (total, loyalty_pts, customer_id))
        update_customer_tier(conn, customer_id)
        c.execute("""INSERT INTO loyalty_txn
            (customer_id,bill_id,points,type,description)
            VALUES (?,?,?,?,?)""",
            (customer_id, bill_id, loyalty_pts, "earn", f"Purchase {invoice_no}"))

    # Add account entry
    if d.get("status", "paid") == "paid":
        add_account_entry(conn, branch_id, f"Sales Revenue — {invoice_no}",
                          "Income", "credit", total, invoice_no, cashier_id)

    conn.commit()
    result = dict(c.execute("""
        SELECT b.*, COALESCE(cu.name,'Walk-in') as customer_name
        FROM bills b LEFT JOIN customers cu ON b.customer_id=cu.id
        WHERE b.id=?
    """, (bill_id,)).fetchone())
    result["items"] = processed_items
    conn.close()
    return jsonify(result), 201


@app.route("/api/bills/<int:bid>/refund", methods=["POST"])
@require_auth(roles=["superadmin", "admin", "manager"])
def refund_bill(bid):
    conn = get_db()
    bill = conn.execute("SELECT * FROM bills WHERE id=?", (bid,)).fetchone()
    if not bill:
        conn.close()
        return jsonify({"error": "Bill not found"}), 404
    if bill["status"] == "refunded":
        conn.close()
        return jsonify({"error": "Already refunded"}), 400

    # Restore stock
    items = conn.execute("SELECT * FROM bill_items WHERE bill_id=?", (bid,)).fetchall()
    for item in items:
        conn.execute("UPDATE products SET stock=stock+? WHERE id=?",
                     (item["qty"], item["product_id"]))
        conn.execute("""INSERT INTO inventory_log
            (product_id,branch_id,change_qty,reason,ref_id)
            VALUES (?,?,?,?,?)""",
            (item["product_id"], bill["branch_id"], item["qty"], "return", bill["invoice_no"]))

    # Reverse account entry
    add_account_entry(conn, bill["branch_id"],
                      f"Refund — {bill['invoice_no']}", "Income", "debit",
                      bill["total"], bill["invoice_no"], request.user["sub"])

    conn.execute("UPDATE bills SET status='refunded' WHERE id=?", (bid,))
    conn.commit()
    conn.close()
    return jsonify({"message": "Refunded successfully"})


# ─── CUSTOMERS ────────────────────────────────────────────────────

@app.route("/api/customers", methods=["GET"])
@require_auth()
def get_customers():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    q = request.args.get("q", "")
    tier = request.args.get("tier")
    limit = int(request.args.get("limit", 50))
    offset = int(request.args.get("offset", 0))

    wheres = ["is_active=1"]
    params = []
    if q:
        wheres.append("(name LIKE ? OR phone LIKE ? OR email LIKE ?)")
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    if tier:
        wheres.append("tier=?")
        params.append(tier)

    conn = get_db()
    sql = f"SELECT * FROM customers WHERE {' AND '.join(wheres)} ORDER BY total_spent DESC LIMIT ? OFFSET ?"
    rows = rows_to_list(conn.execute(sql, params + [limit, offset]).fetchall())
    total = conn.execute(f"SELECT COUNT(*) as cnt FROM customers WHERE {' AND '.join(wheres)}", params).fetchone()["cnt"]
    stats = conn.execute("""
        SELECT COUNT(*) as total,
               SUM(CASE WHEN tier='Diamond' THEN 1 ELSE 0 END) as diamond,
               SUM(CASE WHEN tier='Gold' THEN 1 ELSE 0 END) as gold,
               SUM(CASE WHEN tier='Silver' THEN 1 ELSE 0 END) as silver,
               SUM(CASE WHEN tier='Bronze' THEN 1 ELSE 0 END) as bronze,
               AVG(loyalty_points) as avg_points,
               AVG(CASE WHEN visit_count>0 THEN 1.0 ELSE 0 END)*100 as repeat_rate
        FROM customers WHERE is_active=1
    """).fetchone()
    conn.close()
    return jsonify({
        "customers": rows, "total": total, "limit": limit, "offset": offset,
        "stats": dict(stats)
    })


@app.route("/api/customers", methods=["POST"])
@require_auth()
def create_customer():
    d = request.get_json()
    if not d.get("name"):
        return jsonify({"error": "name is required"}), 400
    conn = get_db()
    try:
        conn.execute("""INSERT INTO customers
            (name,phone,email,address,dob,branch_id)
            VALUES (?,?,?,?,?,?)""", (
            d["name"], d.get("phone"), d.get("email"),
            d.get("address"), d.get("dob"),
            d.get("branch_id", request.user.get("branch"))
        ))
        conn.commit()
        cid = conn.execute("SELECT last_insert_rowid() as id").fetchone()["id"]
        cust = dict(conn.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone())
        conn.close()
        return jsonify(cust), 201
    except Exception as e:
        conn.close()
        return jsonify({"error": str(e)}), 400


@app.route("/api/customers/<int:cid>", methods=["PUT"])
@require_auth()
def update_customer(cid):
    d = request.get_json()
    conn = get_db()
    fields, vals = [], []
    for f in ["name","phone","email","address","dob"]:
        if f in d:
            fields.append(f"{f}=?"); vals.append(d[f])
    if not fields:
        conn.close()
        return jsonify({"error": "Nothing to update"}), 400
    vals.append(cid)
    conn.execute(f"UPDATE customers SET {','.join(fields)} WHERE id=?", vals)
    conn.commit()
    cust = dict(conn.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone())
    conn.close()
    return jsonify(cust)


@app.route("/api/customers/<int:cid>/history", methods=["GET"])
@require_auth()
def customer_history(cid):
    conn = get_db()
    bills = rows_to_list(conn.execute("""
        SELECT invoice_no,total,payment_mode,status,created_at
        FROM bills WHERE customer_id=? ORDER BY id DESC LIMIT 20
    """, (cid,)).fetchall())
    loyalty = rows_to_list(conn.execute("""
        SELECT points,type,description,created_at
        FROM loyalty_txn WHERE customer_id=? ORDER BY id DESC LIMIT 20
    """, (cid,)).fetchall())
    conn.close()
    return jsonify({"bills": bills, "loyalty": loyalty})


# ─── INVENTORY ────────────────────────────────────────────────────

@app.route("/api/inventory", methods=["GET"])
@require_auth()
def get_inventory():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    conn = get_db()
    products = rows_to_list(conn.execute(
        "SELECT * FROM products WHERE branch_id=? AND is_active=1 ORDER BY category,name",
        (branch_id,)
    ).fetchall())
    low_stock = [p for p in products if p["stock"] <= p["reorder_at"]]
    stats = conn.execute("""
        SELECT COUNT(*) as total_skus,
               SUM(stock) as total_units,
               SUM(stock*cost) as stock_value,
               SUM(stock*price) as retail_value
        FROM products WHERE branch_id=? AND is_active=1
    """, (branch_id,)).fetchone()
    conn.close()
    return jsonify({
        "products": products,
        "low_stock_count": len(low_stock),
        "low_stock": low_stock,
        "stats": dict(stats)
    })


@app.route("/api/inventory/adjust", methods=["POST"])
@require_auth(roles=["superadmin","admin","manager"])
def adjust_inventory():
    d = request.get_json()
    pid = d.get("product_id")
    qty = int(d.get("qty", 0))
    reason = d.get("reason", "adjustment")
    if not pid or qty == 0:
        return jsonify({"error": "product_id and qty required"}), 400
    conn = get_db()
    conn.execute("UPDATE products SET stock=MAX(0,stock+?), updated_at=datetime('now') WHERE id=?",
                 (qty, pid))
    branch_id = request.user.get("branch")
    conn.execute("""INSERT INTO inventory_log
        (product_id,branch_id,change_qty,reason)
        VALUES (?,?,?,?)""", (pid, branch_id, qty, reason))
    conn.commit()
    product = dict(conn.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone())
    conn.close()
    return jsonify({"message": "Adjusted", "product": product})


# ─── ACCOUNTS / FINANCE ───────────────────────────────────────────

@app.route("/api/accounts", methods=["GET"])
@require_auth()
def get_accounts():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    txn_type = request.args.get("type")
    limit = int(request.args.get("limit", 50))
    conn = get_db()
    wheres = ["branch_id=?"]
    params = [branch_id]
    if txn_type:
        wheres.append("type=?"); params.append(txn_type)

    rows = rows_to_list(conn.execute(
        f"SELECT * FROM accounts WHERE {' AND '.join(wheres)} ORDER BY id DESC LIMIT ?",
        params + [limit]
    ).fetchall())

    summary = conn.execute("""
        SELECT
            SUM(CASE WHEN type='credit' THEN amount ELSE 0 END) as total_income,
            SUM(CASE WHEN type='debit' THEN amount ELSE 0 END) as total_expense
        FROM accounts WHERE branch_id=?
    """, (branch_id,)).fetchone()

    pay_split = rows_to_list(conn.execute("""
        SELECT payment_mode, COUNT(*) as cnt, SUM(total) as amount
        FROM bills WHERE branch_id=? AND status='paid'
        AND DATE(created_at) = DATE('now')
        GROUP BY payment_mode
    """, (branch_id,)).fetchall())

    conn.close()
    return jsonify({
        "entries": rows,
        "summary": dict(summary),
        "today_payment_split": pay_split
    })


@app.route("/api/accounts", methods=["POST"])
@require_auth(roles=["superadmin","admin","manager"])
def add_account():
    d = request.get_json()
    conn = get_db()
    branch_id = d.get("branch_id", request.user.get("branch"))
    add_account_entry(conn, branch_id, d["description"], d.get("category","Expense"),
                      d["type"], float(d["amount"]), d.get("ref_id"), request.user["sub"])
    conn.commit()
    conn.close()
    return jsonify({"message": "Entry added"}), 201


# ─── CAMPAIGNS / MARKETING ────────────────────────────────────────

@app.route("/api/campaigns", methods=["GET"])
@require_auth()
def get_campaigns():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    conn = get_db()
    rows = rows_to_list(conn.execute(
        "SELECT * FROM campaigns ORDER BY id DESC"
    ).fetchall())
    stats = conn.execute("""
        SELECT COUNT(*) as total,
               SUM(CASE WHEN status IN ('live','active') THEN 1 ELSE 0 END) as active,
               SUM(reach) as total_reach,
               SUM(revenue) as total_revenue
        FROM campaigns
    """).fetchone()
    automations = rows_to_list(conn.execute(
        "SELECT * FROM automations WHERE branch_id=1 ORDER BY id"
    ).fetchall())
    conn.close()
    return jsonify({"campaigns": rows, "stats": dict(stats), "automations": automations})


@app.route("/api/campaigns", methods=["POST"])
@require_auth(roles=["superadmin","admin","manager"])
def create_campaign():
    d = request.get_json()
    if not d.get("name"):
        return jsonify({"error": "name is required"}), 400
    conn = get_db()
    conn.execute("""INSERT INTO campaigns
        (name,type,segment,message,status,scheduled_at,ends_at,branch_id,created_by)
        VALUES (?,?,?,?,?,?,?,?,?)""", (
        d["name"], d.get("type","Email"), d.get("segment","All"),
        d.get("message",""), d.get("status","draft"),
        d.get("scheduled_at"), d.get("ends_at"),
        d.get("branch_id", request.user.get("branch")), request.user["sub"]
    ))
    conn.commit()
    cid = conn.execute("SELECT last_insert_rowid() as id").fetchone()["id"]
    camp = dict(conn.execute("SELECT * FROM campaigns WHERE id=?", (cid,)).fetchone())
    conn.close()
    return jsonify(camp), 201


@app.route("/api/campaigns/<int:cid>", methods=["PUT"])
@require_auth(roles=["superadmin","admin","manager"])
def update_campaign(cid):
    d = request.get_json()
    conn = get_db()
    fields, vals = [], []
    for f in ["name","type","segment","message","status","ends_at"]:
        if f in d:
            fields.append(f"{f}=?"); vals.append(d[f])
    if fields:
        vals.append(cid)
        conn.execute(f"UPDATE campaigns SET {','.join(fields)} WHERE id=?", vals)
        conn.commit()
    camp = dict(conn.execute("SELECT * FROM campaigns WHERE id=?", (cid,)).fetchone())
    conn.close()
    return jsonify(camp)


@app.route("/api/automations/<int:aid>/toggle", methods=["POST"])
@require_auth(roles=["superadmin","admin","manager"])
def toggle_automation(aid):
    conn = get_db()
    auto = conn.execute("SELECT status FROM automations WHERE id=?", (aid,)).fetchone()
    new_status = "paused" if auto["status"] == "active" else "active"
    conn.execute("UPDATE automations SET status=? WHERE id=?", (new_status, aid))
    conn.commit()
    conn.close()
    return jsonify({"status": new_status})


# ─── ANALYTICS ────────────────────────────────────────────────────

@app.route("/api/analytics", methods=["GET"])
@require_auth()
def analytics():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    days = int(request.args.get("days", 30))
    since = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()

    conn = get_db()
    c = conn.cursor()

    # Revenue over period
    daily_revenue = rows_to_list(c.execute("""
        SELECT DATE(created_at) as date,
               SUM(total) as revenue,
               COUNT(*) as orders,
               AVG(total) as avg_order
        FROM bills WHERE branch_id=? AND status='paid' AND DATE(created_at)>=?
        GROUP BY DATE(created_at) ORDER BY date
    """, (branch_id, since)).fetchall())

    # Revenue by payment mode
    by_payment = rows_to_list(c.execute("""
        SELECT payment_mode, COUNT(*) as cnt,
               SUM(total) as amount,
               ROUND(100.0*SUM(total)/(SELECT SUM(total) FROM bills
               WHERE branch_id=? AND status='paid' AND DATE(created_at)>=?),1) as pct
        FROM bills WHERE branch_id=? AND status='paid' AND DATE(created_at)>=?
        GROUP BY payment_mode ORDER BY amount DESC
    """, (branch_id, since, branch_id, since)).fetchall())

    # Top categories
    top_cats = rows_to_list(c.execute("""
        SELECT p.category, SUM(bi.qty) as qty, SUM(bi.line_total) as revenue
        FROM bill_items bi
        JOIN bills b ON bi.bill_id=b.id
        JOIN products p ON bi.product_id=p.id
        WHERE b.branch_id=? AND b.status='paid' AND DATE(b.created_at)>=?
        GROUP BY p.category ORDER BY revenue DESC
    """, (branch_id, since)).fetchall())

    # Customer acquisition
    customer_stats = c.execute("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN tier='Diamond' THEN 1 ELSE 0 END) as diamond,
            SUM(CASE WHEN tier='Gold' THEN 1 ELSE 0 END) as gold,
            SUM(CASE WHEN tier='Silver' THEN 1 ELSE 0 END) as silver,
            SUM(CASE WHEN tier='Bronze' THEN 1 ELSE 0 END) as bronze,
            AVG(total_spent) as avg_ltv
        FROM customers WHERE is_active=1
    """).fetchone()

    # KPIs
    kpi = c.execute("""
        SELECT COUNT(*) as total_bills,
               SUM(total) as total_revenue,
               AVG(total) as avg_bill,
               SUM(tax_amount) as total_gst
        FROM bills WHERE branch_id=? AND status='paid' AND DATE(created_at)>=?
    """, (branch_id, since)).fetchone()

    conn.close()
    return jsonify({
        "daily_revenue": daily_revenue,
        "by_payment": by_payment,
        "top_categories": top_cats,
        "customer_stats": dict(customer_stats),
        "kpi": dict(kpi),
        "period_days": days,
    })


# ─── BRANCHES ─────────────────────────────────────────────────────

@app.route("/api/branches", methods=["GET"])
@require_auth()
def get_branches():
    conn = get_db()
    rows = rows_to_list(conn.execute(
        "SELECT * FROM branches WHERE is_active=1 ORDER BY name"
    ).fetchall())
    conn.close()
    return jsonify(rows)


@app.route("/api/branches", methods=["POST"])
@require_auth(roles=["superadmin"])
def create_branch():
    d = request.get_json()
    if not d.get("name"):
        return jsonify({"error": "name required"}), 400
    conn = get_db()
    conn.execute("""INSERT INTO branches
        (name,type,city,country,address,phone,email,gst_number,currency,tax_rate)
        VALUES (?,?,?,?,?,?,?,?,?,?)""", (
        d["name"], d.get("type","shop"), d.get("city"), d.get("country","India"),
        d.get("address"), d.get("phone"), d.get("email"),
        d.get("gst_number"), d.get("currency","INR"), d.get("tax_rate",18)
    ))
    conn.commit()
    bid = conn.execute("SELECT last_insert_rowid() as id").fetchone()["id"]
    branch = dict(conn.execute("SELECT * FROM branches WHERE id=?", (bid,)).fetchone())
    conn.close()
    return jsonify(branch), 201


# ─── USERS / STAFF ────────────────────────────────────────────────

@app.route("/api/users", methods=["GET"])
@require_auth(roles=["superadmin","admin","manager"])
def get_users():
    conn = get_db()
    rows = rows_to_list(conn.execute("""
        SELECT u.id,u.name,u.email,u.role,u.branch_id,u.is_active,u.created_at,u.last_login,
               b.name as branch_name
        FROM users u LEFT JOIN branches b ON u.branch_id=b.id
        WHERE u.is_active=1 ORDER BY u.name
    """).fetchall())
    conn.close()
    return jsonify(rows)


@app.route("/api/users", methods=["POST"])
@require_auth(roles=["superadmin","admin"])
def create_user():
    d = request.get_json()
    required = ["name","email","password","role"]
    for f in required:
        if not d.get(f): return jsonify({"error": f"{f} required"}), 400
    if len(d["password"]) < 8:
        return jsonify({"error": "Password min 8 chars"}), 400
    conn = get_db()
    try:
        conn.execute("""INSERT INTO users (name,email,password,role,branch_id)
            VALUES (?,?,?,?,?)""", (
            d["name"], d["email"].lower(), generate_password_hash(d["password"]),
            d["role"], d.get("branch_id")
        ))
        conn.commit()
        uid = conn.execute("SELECT last_insert_rowid() as id").fetchone()["id"]
        user = dict(conn.execute(
            "SELECT id,name,email,role,branch_id,created_at FROM users WHERE id=?", (uid,)
        ).fetchone())
        conn.close()
        return jsonify(user), 201
    except Exception as e:
        conn.close()
        return jsonify({"error": str(e)}), 400


# ─── REPORTS ──────────────────────────────────────────────────────

@app.route("/api/reports/gst", methods=["GET"])
@require_auth(roles=["superadmin","admin","manager"])
def gst_report():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    month = request.args.get("month", datetime.date.today().strftime("%Y-%m"))
    conn = get_db()
    rows = rows_to_list(conn.execute("""
        SELECT bi.tax_pct as tax_rate,
               SUM(bi.qty*bi.unit_price) as taxable_amount,
               SUM(bi.tax_amount) as tax_collected,
               COUNT(DISTINCT b.id) as transactions
        FROM bill_items bi
        JOIN bills b ON bi.bill_id=b.id
        WHERE b.branch_id=? AND strftime('%Y-%m',b.created_at)=? AND b.status='paid'
        GROUP BY bi.tax_pct ORDER BY bi.tax_pct
    """, (branch_id, month)).fetchall())
    total_gst = sum(r["tax_collected"] for r in rows)
    conn.close()
    return jsonify({"month": month, "slabs": rows, "total_gst": round(total_gst, 2)})


@app.route("/api/reports/sales", methods=["GET"])
@require_auth()
def sales_report():
    branch_id = request.args.get("branch_id", request.user.get("branch"))
    from_date = request.args.get("from", (datetime.date.today() - datetime.timedelta(days=30)).isoformat())
    to_date = request.args.get("to", datetime.date.today().isoformat())
    conn = get_db()
    summary = conn.execute("""
        SELECT COUNT(*) as total_bills,
               SUM(total) as total_revenue,
               SUM(tax_amount) as total_gst,
               SUM(discount_amount) as total_discount,
               AVG(total) as avg_bill,
               SUM(CASE WHEN status='refunded' THEN total ELSE 0 END) as refunded
        FROM bills WHERE branch_id=? AND DATE(created_at) BETWEEN ? AND ?
    """, (branch_id, from_date, to_date)).fetchone()
    conn.close()
    return jsonify({"from": from_date, "to": to_date, "summary": dict(summary)})


# ─── STATIC FRONTEND ──────────────────────────────────────────────

@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_frontend(path):
    static_dir = os.path.join(os.path.dirname(__file__), "../frontend")
    if path and os.path.exists(os.path.join(static_dir, path)):
        return send_from_directory(static_dir, path)
    return send_from_directory(static_dir, "index.html")


# ─── HEALTH CHECK ─────────────────────────────────────────────────

@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "version": "1.0.0",
        "app": "NEXUS PRO",
        "timestamp": datetime.datetime.utcnow().isoformat() + "Z"
    })


# ─── ERROR HANDLERS ───────────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Endpoint not found"}), 404
    static_dir = os.path.join(os.path.dirname(__file__), "../frontend")
    return send_from_directory(static_dir, "index.html")


@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": "Internal server error", "detail": str(e)}), 500


if __name__ == "__main__":
    print("🚀 NEXUS PRO — Production Server Starting...")
    init_db()
    seed_db()
    port = int(os.environ.get("PORT", 5000))
    debug = os.environ.get("DEBUG", "false").lower() == "true"
    print(f"✅ Server running on http://0.0.0.0:{port}")
    print(f"📖 API Base: http://0.0.0.0:{port}/api")
    app.run(host="0.0.0.0", port=port, debug=debug)
