import os
import secrets
import sqlite3
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

SQLITE_INTEGER_MAX = 2**63 - 1

load_dotenv()


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        DATABASE=os.environ.get("DATABASE_PATH")
        or str(Path(app.instance_path) / "inventario.sqlite"),
    )
    if test_config:
        app.config.update(test_config)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    def get_db():
        if "db" not in g:
            g.db = sqlite3.connect(app.config["DATABASE"])
            g.db.row_factory = sqlite3.Row
            g.db.execute("PRAGMA foreign_keys = ON")
        return g.db

    @app.teardown_appcontext
    def close_db(_error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def init_db():
        db = get_db()
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tools (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                code TEXT NOT NULL UNIQUE,
                quantity INTEGER NOT NULL DEFAULT 0 CHECK (quantity >= 0),
                min_stock INTEGER NOT NULL DEFAULT 0 CHECK (min_stock >= 0),
                location TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );
            CREATE TABLE IF NOT EXISTS movements (
                id INTEGER PRIMARY KEY,
                tool_id INTEGER NOT NULL REFERENCES tools(id),
                user_id INTEGER NOT NULL REFERENCES users(id),
                movement_type TEXT NOT NULL CHECK (movement_type IN ('entrada', 'salida')),
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            );
            """
        )
        db.commit()

    with app.app_context():
        init_db()

    def csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return session["csrf_token"]

    @app.before_request
    def protect_forms():
        csrf_token()
        if request.method == "POST":
            submitted = request.form.get("csrf_token", "")
            if not secrets.compare_digest(session["csrf_token"], submitted):
                abort(400, description="La sesión del formulario venció. Recarga la página.")

    @app.context_processor
    def inject_template_values():
        return {"csrf_token": csrf_token}

    def login_required(view):
        @wraps(view)
        def wrapped_view(**kwargs):
            if g.get("user") is None:
                return redirect(url_for("login"))
            return view(**kwargs)

        return wrapped_view

    @app.before_request
    def load_logged_in_user():
        user_id = session.get("user_id")
        g.user = (
            get_db().execute("SELECT id, username FROM users WHERE id = ?", (user_id,)).fetchone()
            if user_id is not None
            else None
        )

    def user_count():
        return get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def parse_nonnegative_int(value, label):
        try:
            number = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{label} debe ser un número entero.") from None
        if number < 0:
            raise ValueError(f"{label} no puede ser negativo.")
        if number > SQLITE_INTEGER_MAX:
            raise ValueError(f"{label} está fuera del rango permitido por SQLite.")
        return number

    @app.route("/")
    @login_required
    def dashboard():
        db = get_db()
        query = request.args.get("q", "").strip()
        search = f"%{query}%"
        tools = db.execute(
            """
            SELECT * FROM tools
            WHERE name LIKE ? OR code LIKE ? OR location LIKE ?
            ORDER BY CASE WHEN quantity <= min_stock THEN 0 ELSE 1 END, name COLLATE NOCASE
            """,
            (search, search, search),
        ).fetchall()
        stats = db.execute(
            """
            SELECT COUNT(*) AS tool_count,
                   COALESCE(SUM(quantity), 0) AS total_quantity,
                   SUM(CASE WHEN quantity <= min_stock THEN 1 ELSE 0 END) AS low_count
            FROM tools
            """
        ).fetchone()
        return render_template("dashboard.html", tools=tools, stats=stats, query=query)

    @app.route("/setup", methods=["GET", "POST"])
    def setup():
        if user_count():
            return redirect(url_for("login"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            if len(username) < 3:
                flash("El usuario debe tener al menos 3 caracteres.", "error")
            elif len(password) < 8:
                flash("La contraseña debe tener al menos 8 caracteres.", "error")
            else:
                db = get_db()
                db.execute("BEGIN IMMEDIATE")
                if user_count():
                    db.rollback()
                    return redirect(url_for("login"))
                cursor = db.execute(
                    "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                    (username, generate_password_hash(password)),
                )
                db.commit()
                session.clear()
                session["user_id"] = cursor.lastrowid
                return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="setup")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not user_count():
            return redirect(url_for("setup"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            user = get_db().execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            if user is None or not check_password_hash(user["password_hash"], password):
                flash("Usuario o contraseña incorrectos.", "error")
            else:
                session.clear()
                session["user_id"] = user["id"]
                return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="login")

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.post("/tools/new")
    @login_required
    def create_tool():
        name = request.form.get("name", "").strip()
        code = request.form.get("code", "").strip()
        location = request.form.get("location", "").strip()
        try:
            quantity = parse_nonnegative_int(request.form.get("quantity"), "La existencia")
            min_stock = parse_nonnegative_int(request.form.get("min_stock"), "El mínimo")
            if not name or not code:
                raise ValueError("El nombre y el código son obligatorios.")
            if len(name) > 120 or len(code) > 40:
                raise ValueError("El nombre o el código es demasiado largo.")
            db = get_db()
            cursor = db.execute(
                """
                INSERT INTO tools (name, code, quantity, min_stock, location)
                VALUES (?, ?, ?, ?, ?)
                """,
                (name, code, quantity, min_stock, location),
            )
            tool_id = cursor.lastrowid
            if quantity:
                db.execute(
                    """
                    INSERT INTO movements (tool_id, user_id, movement_type, quantity, note)
                    VALUES (?, ?, 'entrada', ?, 'Existencia inicial')
                    """,
                    (tool_id, g.user["id"], quantity),
                )
            db.commit()
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("dashboard"))
        except sqlite3.IntegrityError:
            get_db().rollback()
            flash("Ya existe una herramienta con ese código.", "error")
            return redirect(url_for("dashboard"))
        flash("Herramienta registrada.", "success")
        return redirect(url_for("dashboard"))

    @app.post("/tools/<int:tool_id>/movement")
    @login_required
    def register_movement(tool_id):
        movement_type = request.form.get("movement_type", "")
        try:
            quantity = parse_nonnegative_int(request.form.get("quantity"), "La cantidad")
            if quantity == 0:
                raise ValueError("La cantidad debe ser mayor que cero.")
            if movement_type not in ("entrada", "salida"):
                raise ValueError("Selecciona una entrada o una salida válida.")
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("dashboard"))

        db = get_db()
        try:
            db.execute("BEGIN IMMEDIATE")
            tool = db.execute("SELECT quantity FROM tools WHERE id = ?", (tool_id,)).fetchone()
            if tool is None:
                abort(404)
            if movement_type == "salida" and quantity > tool["quantity"]:
                db.rollback()
                flash("No hay existencias suficientes para registrar esa salida.", "error")
                return redirect(url_for("dashboard"))
            adjustment = quantity if movement_type == "entrada" else -quantity
            db.execute(
                "UPDATE tools SET quantity = quantity + ? WHERE id = ?",
                (adjustment, tool_id),
            )
            db.execute(
                """
                INSERT INTO movements (tool_id, user_id, movement_type, quantity, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    tool_id,
                    g.user["id"],
                    movement_type,
                    quantity,
                    request.form.get("note", "").strip(),
                ),
            )
            db.commit()
        except sqlite3.Error:
            db.rollback()
            raise
        flash(f"{movement_type.capitalize()} registrada.", "success")
        return redirect(url_for("dashboard"))

    @app.get("/tools/<int:tool_id>")
    @login_required
    def tool_detail(tool_id):
        db = get_db()
        tool = db.execute("SELECT * FROM tools WHERE id = ?", (tool_id,)).fetchone()
        if tool is None:
            abort(404)
        movements = db.execute(
            """
            SELECT movements.*, users.username
            FROM movements JOIN users ON users.id = movements.user_id
            WHERE tool_id = ?
            ORDER BY movements.id DESC LIMIT 50
            """,
            (tool_id,),
        ).fetchall()
        return render_template("tool_detail.html", tool=tool, movements=movements)

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
