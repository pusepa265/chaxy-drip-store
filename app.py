import os
import re
import random
import sqlite3
from functools import wraps
from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    send_from_directory,
    session,
)
from werkzeug.utils import secure_filename

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DB_PATH") or os.path.join(BASE_DIR, "chaxy_drip.db")
UPLOAD_FOLDER = os.environ.get("UPLOAD_FOLDER") or os.path.join(BASE_DIR, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

CATEGORIES = [
    "PANTS",
    "CAPS",
    "SANDALS",
    "CLOGS",
    "UNDERWEARS",
    "SNEAKERS",
    "HOODIES",
    "T-SHIRTS",
    "JACKETS",
    "SHORTS",
    "SOCKS",
    "ACCESSORIES",
]

app = Flask(__name__)

from payment_paychangu import pay_bp
app.register_blueprint(pay_bp)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-chaxy-secret-key")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "chaxy2026")
CURRENCY = os.environ.get("STORE_CURRENCY", "MWK")

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(os.path.join(BASE_DIR, "static", "images"), exist_ok=True)



DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_PG = DATABASE_URL.startswith(("postgres://", "postgresql://"))

if USE_PG:
    import psycopg
    from psycopg.rows import dict_row

class _CursorWrapper:
    def __init__(self, cur, is_pg):
        self._cur = cur
        self._is_pg = is_pg
        self.lastrowid = None

    def execute(self, sql, params=()):
        if self._is_pg:
            sql_pg = sql.replace("?", "%s")
            sql_pg = re.sub(r"\bINSERT\s+OR\s+IGNORE\b", "INSERT", sql_pg, flags=re.I)
            if sql_pg.lstrip().upper().startswith("INSERT") and "RETURNING" not in sql_pg.upper():
                sql_pg = sql_pg.rstrip().rstrip(";") + " RETURNING id"
                self._cur.execute(sql_pg, params)
                row = self._cur.fetchone()
                self.lastrowid = row["id"] if row else None
            else:
                self._cur.execute(sql_pg, params)
        else:
            self._cur.execute(sql, params)
            self.lastrowid = getattr(self._cur, "lastrowid", None)
        return self

    def executemany(self, sql, seq_of_params):
        if self._is_pg:
            sql_pg = sql.replace("?", "%s")
            self._cur.executemany(sql_pg, seq_of_params)
        else:
            self._cur.executemany(sql, seq_of_params)
        return self

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

class _ConnWrapper:
    def __init__(self, conn, is_pg):
        self._conn = conn
        self._is_pg = is_pg

    def execute(self, sql, params=()):
        cur = self.cursor()
        return cur.execute(sql, params)

    def cursor(self):
        return _CursorWrapper(self._conn.cursor(), self._is_pg)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()


def _first_val(row):
    if row is None:
        return 0
    if isinstance(row, dict):
        return next(iter(row.values()))
    if hasattr(row, "keys"):
        return row[next(iter(row.keys()))]
    return row[0]

def get_db():
    if USE_PG:
        conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
        return _ConnWrapper(conn, True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return _ConnWrapper(conn, False)



def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def init_db():
    conn = get_db()
    cur = conn.cursor()

    if USE_PG:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                price DOUBLE PRECISION NOT NULL CHECK(price >= 0),
                stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
                sold_count INTEGER NOT NULL DEFAULT 0 CHECK(sold_count >= 0),
                description TEXT DEFAULT '',
                image_url TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS purchases (
                id SERIAL PRIMARY KEY,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                customer_email TEXT DEFAULT '',
                delivery_address TEXT NOT NULL,
                product_id INTEGER NOT NULL REFERENCES products(id),
                product_name TEXT NOT NULL,
                category TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                unit_price DOUBLE PRECISION NOT NULL CHECK(unit_price >= 0),
                total_price DOUBLE PRECISION NOT NULL CHECK(total_price >= 0),
                payment_method TEXT DEFAULT '',
                payment_status TEXT DEFAULT 'PENDING_PAYMENT',
                charge_id TEXT,
                purchased_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS image_blobs (
                filename TEXT PRIMARY KEY,
                mime_type TEXT NOT NULL,
                data BYTEA NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

    else:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                price REAL NOT NULL CHECK(price >= 0),
                stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
                sold_count INTEGER NOT NULL DEFAULT 0 CHECK(sold_count >= 0),
                description TEXT DEFAULT '',
                image_url TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS purchases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                customer_email TEXT DEFAULT '',
                delivery_address TEXT NOT NULL,
                product_id INTEGER NOT NULL,
                product_name TEXT NOT NULL,
                category TEXT NOT NULL,
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                unit_price REAL NOT NULL CHECK(unit_price >= 0),
                total_price REAL NOT NULL CHECK(total_price >= 0),
                purchased_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id)
            )
            """
        )

        cur.execute("""
        CREATE TABLE IF NOT EXISTS image_blobs (
            filename TEXT PRIMARY KEY,
            mime_type TEXT NOT NULL,
            data BLOB NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Seed sample products only when table is empty
    count = _first_val(cur.execute("SELECT COUNT(*) FROM products").fetchone())
    if count == 0 and os.getenv("SEED_SAMPLE_DATA", "0") == "1":
        logo_fallback = "/static/images/chaxy-logo.png"
        samples = [
            ("07 Patch Heavy Hoodie", "HOODIES", 45000, 12, "Boxy streetwear hoodie.", logo_fallback),
            ("Cargo Utility Pants", "PANTS", 38000, 10, "Relaxed fit multi-pocket pants.", logo_fallback),
            ("Structured Drip Cap", "CAPS", 15000, 20, "Embroidered street cap.", logo_fallback),
            ("Slide Sandals Pro", "SANDALS", 18000, 15, " cushioned everyday sandals.", logo_fallback),
            ("Foam Street Clogs", "CLOGS", 24000, 9, "Breathable sculpted clogs.", logo_fallback),
            ("3-Pack Cotton Boxers", "UNDERWEARS", 16000, 25, "Soft waistband pack.", logo_fallback),
            ("Chunky Runner Sneakers", "SNEAKERS", 65000, 8, "High-contrast daily sneakers.", logo_fallback),
            ("Oversized Boxy Tee", "T-SHIRTS", 22000, 18, "Heavyweight cotton tee.", logo_fallback),
        ]
        cur.executemany(
            """
            INSERT INTO products (name, category, price, stock, description, image_url)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            samples,
        )

    try:
        cur.execute("ALTER TABLE purchases ADD COLUMN IF NOT EXISTS charge_id TEXT")
    except Exception:
        pass
    conn.commit()
    conn.close()


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return jsonify({"error": "Admin authentication required."}), 401
        return fn(*args, **kwargs)

    return wrapper


@app.route("/")
def index():
    logo_exists = os.path.exists(os.path.join(BASE_DIR, "static", "images", "chaxy-logo.png"))
    logo_url = (
        "/static/images/chaxy-logo.png"
        if logo_exists
        else "/static/images/chaxy-logo.png"
    )
    return render_template(
        "index.html",
        categories=CATEGORIES,
        currency=CURRENCY,
        logo_url=logo_url,
        is_admin=bool(session.get("is_admin")),
    )


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    upload_dir = app.config["UPLOAD_FOLDER"]
    full_path = os.path.join(upload_dir, filename)
    if os.path.isfile(full_path):
        return send_from_directory(upload_dir, filename)
    try:
        conn = get_db()
        row = conn.execute(
            "SELECT mime_type, data FROM image_blobs WHERE filename = ?",
            (filename,),
        ).fetchone()
        conn.close()
        if row:
            r = dict(row)
            if r.get("data"):
                from flask import Response
                payload = r["data"]
                mime = r.get("mime_type") or "image/jpeg"
                etag = hashlib.md5(payload).hexdigest()
                resp = Response(payload, mimetype=mime)
                resp.headers["Cache-Control"] = "public, max-age=86400"
                resp.headers["ETag"] = f'"{etag}"'
                return resp
    except Exception:
        pass
    logo_dir = os.path.join(BASE_DIR, "static", "images")
    if os.path.isfile(os.path.join(logo_dir, "chaxy-logo.png")):
        resp = send_from_directory(logo_dir, "chaxy-logo.png", max_age=86400)
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp
    return send_from_directory(upload_dir, filename)


# ---------- Auth Routes ----------
@app.route("/api/admin/captcha", methods=["GET"])
def get_admin_captcha():
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "".join(random.choices(chars, k=6))
    session["admin_captcha"] = code
    return jsonify({"captcha": code})


@app.route("/api/admin/login", methods=["POST"])
def admin_login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    captcha_input = (data.get("captcha") or "").strip().upper()

    # Expire immediately on verification attempt (success or failure)
    expected_captcha = session.pop("admin_captcha", None)
    if not expected_captcha:
        return jsonify({"error": "CAPTCHA expired. Please enter the new code."}), 400
    if captcha_input != expected_captcha:
        return jsonify({"error": "Invalid or expired CAPTCHA code. A new code has been generated."}), 400

    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        session["is_admin"] = True
        return jsonify({"ok": True, "is_admin": True})

    return jsonify({"error": "Invalid username or password."}), 401



@app.route("/api/admin/logout", methods=["POST"])
def admin_logout():
    session.pop("is_admin", None)
    return jsonify({"ok": True, "is_admin": False})


@app.route("/api/admin/status", methods=["GET"])
def admin_status():
    return jsonify({"is_admin": bool(session.get("is_admin"))})


# ---------- Product & Inventory Routes ----------
@app.route("/api/products", methods=["GET"])
def list_products():
    category = (request.args.get("category") or "").strip().upper()
    in_stock_only = request.args.get("in_stock_only") == "1"

    query = "SELECT * FROM products WHERE 1=1"
    params = []

    if category and category != "ALL":
        query += " AND UPPER(category) = ?"
        params.append(category)

    if in_stock_only:
        query += " AND stock > 0"

    query += " ORDER BY id DESC"

    conn = get_db()
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/products", methods=["POST"])
@admin_required
def create_product():
    name = (request.form.get("name") or "").strip()
    category = (request.form.get("category") or "").strip().upper()
    description = (request.form.get("description") or "").strip()

    try:
        price = float(request.form.get("price", 0))
        stock = int(request.form.get("stock", 0))
    except ValueError:
        return jsonify({"error": "Price must be a number and stock must be an integer."}), 400

    if not name or category not in CATEGORIES or price < 0 or stock < 0:
        return jsonify({"error": "Invalid product fields or category."}), 400

    image_url = "/static/images/chaxy-logo.png"
    file = request.files.get("image")
    if file and file.filename:
        if not allowed_file(file.filename):
            return jsonify({"error": "Unsupported image type (use png, jpg, jpeg, webp)."}), 400
        safe_name = secure_filename(file.filename)
        saved_name = f"{os.urandom(4).hex()}_{safe_name}"
        file.save(os.path.join(app.config["UPLOAD_FOLDER"], saved_name))
        try:
            with open(os.path.join(app.config["UPLOAD_FOLDER"], saved_name), "rb") as fh:
                blob_data = fh.read()
            conn_b = get_db()
            mime = file.mimetype or "image/jpeg"
            if os.environ.get("DATABASE_URL", "").startswith("postgres"):
                conn_b.execute("INSERT INTO image_blobs (filename, mime_type, data) VALUES (%s, %s, %s) ON CONFLICT (filename) DO UPDATE SET mime_type = EXCLUDED.mime_type, data = EXCLUDED.data", (saved_name, mime, blob_data))
            else:
                conn_b.execute("INSERT OR REPLACE INTO image_blobs (filename, mime_type, data) VALUES (?, ?, ?)", (saved_name, mime, blob_data))
            conn_b.commit()
            conn_b.close()
        except Exception:
            pass
        image_url = f"/uploads/{saved_name}"

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO products (name, category, price, stock, sold_count, description, image_url)
        VALUES (?, ?, ?, ?, 0, ?, ?)
        """,
        (name, category, price, stock, description, image_url),
    )
    new_id = cur.lastrowid
    conn.commit()
    product = dict(conn.execute("SELECT * FROM products WHERE id = ?", (new_id,)).fetchone())
    conn.close()

    return jsonify(product), 201


@app.route("/api/products/<int:product_id>/stock", methods=["PATCH"])
@admin_required
def update_stock(product_id):
    data = request.get_json(silent=True) or {}
    try:
        stock = int(data["stock"])
        if stock < 0:
            raise ValueError()
    except (KeyError, ValueError, TypeError):
        return jsonify({"error": "Stock must be a non-negative integer."}), 400

    conn = get_db()
    cur = conn.cursor()
    cur.execute("UPDATE products SET stock = ? WHERE id = ?", (stock, product_id))
    if cur.rowcount == 0:
        conn.close()
        return jsonify({"error": "Product not found."}), 404
    conn.commit()
    row = dict(conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone())
    conn.close()
    return jsonify(row)


# ---------- Purchases & Revenue Routes ----------
@app.route("/api/purchases", methods=["POST"])
def create_purchase():
    data = request.get_json(silent=True) or {}
    customer_name = (data.get("customer_name") or "").strip()
    customer_phone = (data.get("customer_phone") or "").strip()
    customer_email = (data.get("customer_email") or "").strip()
    delivery_address = (data.get("delivery_address") or "").strip()
    items = data.get("items") or []

    payment_method = (data.get("payment_method") or "").strip().upper()
    if payment_method not in ("AIRTEL_MONEY", "TNM_MPAMBA"):
        return jsonify({"error": "Select Airtel Money or TNM Mpamba."}), 400

        return jsonify({"error": "Name, phone, and delivery address are required."}), 400
    if not isinstance(items, list) or len(items) == 0:
        return jsonify({"error": "Your cart is empty."}), 400

    conn = get_db()
    cur = conn.cursor()
    try:
        cur.execute("BEGIN")
        created_orders = []

        for item in items:
            product_id = int(item.get("product_id"))
            qty = int(item.get("quantity", 0))
            if qty <= 0:
                raise ValueError("Invalid item quantity.")

            product = cur.execute(
                "SELECT * FROM products WHERE id = ?", (product_id,)
            ).fetchone()
            if not product:
                raise LookupError(f"Product #{product_id} not found.")
            if product["stock"] < qty:
                raise ValueError(
                    f"Insufficient stock for {product['name']} (available: {product['stock']})."
                )

            unit_price = float(product["price"])
            total_price = unit_price * qty

            cur.execute(
                """
                UPDATE products
                SET stock = stock - ?, sold_count = sold_count + ?
                WHERE id = ?
                """,
                (qty, qty, product_id),
            )

            cur.execute(
                """
                INSERT INTO purchases (
                    customer_name, customer_phone, customer_email, delivery_address,
                    product_id, product_name, category, quantity, unit_price, total_price, payment_method, payment_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    customer_name,
                    customer_phone,
                    customer_email,
                    delivery_address,
                    product_id,
                    product["name"],
                    product["category"],
                    qty,
                    unit_price,
                    total_price,
                    payment_method,
                    "PENDING_PAYMENT",
                    ),
            )
            created_orders.append(cur.lastrowid)

        conn.commit()
        return jsonify({"ok": True, "purchase_ids": created_orders, "payment_method": payment_method}), 201
    except LookupError as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 404
    except ValueError as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    except Exception:
        conn.rollback()
        return jsonify({"error": "Could not complete purchase."}), 500
    finally:
        conn.close()


@app.route("/api/admin/summary", methods=["GET"])
@admin_required
def admin_summary():
    conn = get_db()
    total_revenue = _first_val(conn.execute("SELECT COALESCE(SUM(total_price), 0) FROM purchases").fetchone())
    total_units_sold = _first_val(conn.execute("SELECT COALESCE(SUM(quantity), 0) FROM purchases").fetchone())
    total_stock_units = _first_val(conn.execute("SELECT COALESCE(SUM(stock), 0) FROM products").fetchone())
    total_orders = _first_val(conn.execute("SELECT COUNT(*) FROM purchases").fetchone())
    category_breakdown = [
        dict(r)
        for r in conn.execute(
            """
            SELECT
                p.category,
                COALESCE(SUM(p.stock), 0) AS available_stock,
                COALESCE(SUM(p.sold_count), 0) AS sold_units,
                COALESCE((
                    SELECT SUM(pu.total_price)
                    FROM purchases pu
                    WHERE pu.category = p.category
                ), 0) AS revenue
            FROM products p
            GROUP BY p.category
            ORDER BY p.category ASC
            """
        ).fetchall()
    ]

    purchases = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM purchases ORDER BY id DESC LIMIT 200"
        ).fetchall()
    ]
    conn.close()

    return jsonify(
        {
            "total_revenue": float(total_revenue),
            "total_units_sold": int(total_units_sold),
            "total_stock_units": int(total_stock_units),
            "total_orders": int(total_orders),
            "category_breakdown": category_breakdown,
            "purchases": purchases,
        }
    )


init_db()
@app.after_request
def add_no_cache_headers(response):
    if request.path.startswith("/api/admin/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.route("/admin")
def admin_portal():
    return render_template("index.html", currency=session.get("currency", "MWK"), is_admin=bool(session.get("is_admin")), portal_view="admin")

@app.route("/api/admin/products/delete-all", methods=["POST"])
@admin_required
def admin_delete_all_products():
    conn = get_db()
    try:
        count_row = conn.execute("SELECT COUNT(*) AS cnt FROM products").fetchone()
        if count_row is None:
            deleted = 0
        elif isinstance(count_row, dict):
            deleted = next(iter(count_row.values()), 0)
        else:
            deleted = count_row[0]

        cur = conn.execute("DELETE FROM products")
        conn.commit()
        return jsonify({
            "ok": True,
            "deleted": int(deleted or 0),
            "rowcount": getattr(cur, "rowcount", None),
        })
    except Exception as exc:
        conn.rollback()
        return jsonify({"error": str(exc)}), 400
    finally:
        conn.close()


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)


def mark_purchase_paid_by_charge_id(charge_id: str, decrement_stock: bool = False) -> dict:
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id, product_id, quantity, payment_status FROM purchases WHERE charge_id = ?",
            (charge_id,),
        ).fetchone()
        if not row:
            return {"updated": False, "reason": "purchase_not_found"}

        purchase_id = row["id"] if hasattr(row, "keys") else row[0]
        product_id = row["product_id"] if hasattr(row, "keys") else row[1]
        qty = row["quantity"] if hasattr(row, "keys") else row[2]
        status = (row["payment_status"] if hasattr(row, "keys") else row[3]) or ""

        if status.upper() == "PAID":
            return {"updated": False, "reason": "already_paid", "purchase_id": purchase_id}

        conn.execute(
            "UPDATE purchases SET payment_status = 'PAID' WHERE id = ?",
            (purchase_id,),
        )
        if decrement_stock:
            conn.execute(
                "UPDATE products SET stock = CASE WHEN stock >= ? THEN stock - ? ELSE 0 END, sold_count = COALESCE(sold_count, 0) + ? WHERE id = ?",
                (qty, qty, qty, product_id),
            )
        conn.commit()
        return {"updated": True, "purchase_id": purchase_id}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
