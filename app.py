import os
import sqlite3
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, g
)
from werkzeug.security import generate_password_hash, check_password_hash


app = Flask(__name__)

app.config["SECRET_KEY"] = os.environ.get(
    "SECRET_KEY", "change-this-secret-key-for-your-project"
)

os.makedirs(app.instance_path, exist_ok=True)

DATABASE = os.path.join(app.instance_path, "expenses.db")

CATEGORIES = [
    "Food", "Travel", "Shopping", "Bills",
    "Education", "Health", "Entertainment", "Other"
]

PAYMENT_METHODS = [
    "Cash", "UPI", "Debit Card", "Credit Card", "Net Banking", "Other"
]


# ---------------- DATABASE ----------------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DATABASE)

    db.execute("""
        CREATE TABLE IF NOT EXISTS app_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS user_expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            amount REAL NOT NULL,
            category TEXT NOT NULL,
            expense_date TEXT NOT NULL,
            payment TEXT,
            description TEXT,
            FOREIGN KEY (user_id) REFERENCES app_users(id)
        )
    """)

    db.commit()
    db.close()


# ---------------- LOGIN REQUIRED ----------------

def login_required(view_function):
    @wraps(view_function)
    def wrapped_view(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in first.", "warning")
            return redirect(url_for("login"))
        return view_function(*args, **kwargs)
    return wrapped_view


# ---------------- HOME ----------------

@app.route("/")
def home():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


# ---------------- REGISTER ----------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not full_name or not email or not password:
            flash("Please fill in all fields.", "danger")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must contain at least 6 characters.", "danger")
            return render_template("register.html")

        hashed_password = generate_password_hash(password)

        db = get_db()

        try:
            db.execute(
                """
                INSERT INTO app_users (full_name, email, password)
                VALUES (?, ?, ?)
                """,
                (full_name, email, hashed_password)
            )
            db.commit()

            flash("Registration successful! Please log in.", "success")
            return redirect(url_for("login"))

        except sqlite3.IntegrityError:
            flash("This email is already registered.", "danger")

    return render_template("register.html")


# ---------------- LOGIN ----------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = get_db().execute(
            "SELECT * FROM app_users WHERE email = ?",
            (email,)
        ).fetchone()

        if user and check_password_hash(user["password"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["full_name"] = user["full_name"]

            flash("Welcome back!", "success")
            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "danger")

    return render_template("login.html")


# ---------------- LOGOUT ----------------

@app.route("/logout")
@login_required
def logout():
    session.clear()
    flash("You have logged out successfully.", "success")
    return redirect(url_for("login"))


# ---------------- DASHBOARD / EXPENSE LIST ----------------

@app.route("/dashboard")
@login_required
def dashboard():

    db = get_db()
    user_id = session["user_id"]

    expenses = db.execute(
        """
        SELECT * FROM user_expenses
        WHERE user_id = ?
        ORDER BY expense_date DESC, id DESC
        """,
        (user_id,)
    ).fetchall()

    total = db.execute(
        """
        SELECT COALESCE(SUM(amount), 0)
        FROM user_expenses
        WHERE user_id = ?
        """,
        (user_id,)
    ).fetchone()[0]

    return render_template(
        "expenses.html",
        expenses=expenses,
        total=total,
        full_name=session.get("full_name")
    )


# ---------------- ADD EXPENSE FORM ----------------

@app.route("/add-expense")
@login_required
def add_expense():
    return render_template(
        "expense_form.html",
        expense=None,
        categories=CATEGORIES,
        payment_methods=PAYMENT_METHODS
    )


# ---------------- SAVE EXPENSE ----------------

@app.route("/save-expense", methods=["POST"])
@login_required
def save_expense():

    title = request.form.get("title", "").strip()
    amount_text = request.form.get("amount", "").strip()
    category = request.form.get("category", "")
    expense_date = request.form.get("date", "")
    payment = request.form.get("payment", "")
    description = request.form.get("description", "").strip()

    if not title or not amount_text or not category or not expense_date:
        flash("Please fill in all required fields.", "danger")
        return redirect(url_for("add_expense"))

    try:
        amount = float(amount_text)
        if amount <= 0:
            raise ValueError
    except ValueError:
        flash("Please enter a valid amount greater than zero.", "danger")
        return redirect(url_for("add_expense"))

    if category not in CATEGORIES:
        flash("Please select a valid category.", "danger")
        return redirect(url_for("add_expense"))

    try:
        datetime.strptime(expense_date, "%Y-%m-%d")
    except ValueError:
        flash("Please select a valid date.", "danger")
        return redirect(url_for("add_expense"))

    db = get_db()

    db.execute(
        """
        INSERT INTO user_expenses
        (user_id, title, amount, category, expense_date, payment, description)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session["user_id"], title, amount, category,
            expense_date, payment, description
        )
    )

    db.commit()

    flash("Expense added successfully!", "success")
    return redirect(url_for("dashboard"))


# ---------------- EDIT EXPENSE FORM ----------------

@app.route("/edit-expense/<int:expense_id>")
@login_required
def edit_expense(expense_id):

    expense = get_db().execute(
        """
        SELECT * FROM user_expenses
        WHERE id = ? AND user_id = ?
        """,
        (expense_id, session["user_id"])
    ).fetchone()

    if expense is None:
        flash("Expense not found.", "danger")
        return redirect(url_for("dashboard"))

    return render_template(
        "expense_form.html",
        expense=expense,
        categories=CATEGORIES,
        payment_methods=PAYMENT_METHODS
    )


# ---------------- UPDATE EXPENSE ----------------

@app.route("/update-expense/<int:expense_id>", methods=["POST"])
@login_required
def update_expense(expense_id):

    title = request.form.get("title", "").strip()
    amount_text = request.form.get("amount", "").strip()
    category = request.form.get("category", "")
    expense_date = request.form.get("date", "")
    payment = request.form.get("payment", "")
    description = request.form.get("description", "").strip()

    if not title or not amount_text or not category or not expense_date:
        flash("Please fill in all required fields.", "danger")
        return redirect(url_for("edit_expense", expense_id=expense_id))

    try:
        amount = float(amount_text)
        if amount <= 0:
            raise ValueError
        datetime.strptime(expense_date, "%Y-%m-%d")
    except ValueError:
        flash("Please enter a valid amount and date.", "danger")
        return redirect(url_for("edit_expense", expense_id=expense_id))

    if category not in CATEGORIES:
        flash("Please select a valid category.", "danger")
        return redirect(url_for("edit_expense", expense_id=expense_id))

    db = get_db()

    result = db.execute(
        """
        UPDATE user_expenses
        SET title = ?, amount = ?, category = ?,
            expense_date = ?, payment = ?, description = ?
        WHERE id = ? AND user_id = ?
        """,
        (
            title, amount, category, expense_date,
            payment, description, expense_id, session["user_id"]
        )
    )

    db.commit()

    if result.rowcount == 0:
        flash("Expense not found.", "danger")
    else:
        flash("Expense updated successfully!", "success")

    return redirect(url_for("dashboard"))


# ---------------- DELETE EXPENSE ----------------

@app.route("/delete-expense/<int:expense_id>", methods=["POST"])
@login_required
def delete_expense(expense_id):

    db = get_db()

    result = db.execute(
        """
        DELETE FROM user_expenses
        WHERE id = ? AND user_id = ?
        """,
        (expense_id, session["user_id"])
    )

    db.commit()

    if result.rowcount == 0:
        flash("Expense not found.", "danger")
    else:
        flash("Expense deleted successfully.", "success")

    return redirect(url_for("dashboard"))

    init_db()
# ---------------- RUN APPLICATION ----------------

if __name__ == "__main__":
    app.run(debug=True)
