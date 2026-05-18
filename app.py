from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import sqlite3
from pathlib import Path

app = Flask(__name__)
app.secret_key = "change-this-secret-key"
DB_PATH = Path(__file__).with_name("time_tracking.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS employees (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        email TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin','employee'))
    );
    CREATE TABLE IF NOT EXISTS time_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        employee_id INTEGER NOT NULL,
        check_in TEXT NOT NULL,
        check_out TEXT,
        total_hours REAL DEFAULT 0,
        work_date TEXT NOT NULL,
        FOREIGN KEY(employee_id) REFERENCES employees(id)
    );
    """)
    admin = conn.execute("SELECT id FROM employees WHERE email=?", ("admin@example.com",)).fetchone()
    if not admin:
        conn.execute("INSERT INTO employees(name,email,password_hash,role) VALUES(?,?,?,?)",
                     ("System Admin", "admin@example.com", generate_password_hash("admin123"), "admin"))
        conn.execute("INSERT INTO employees(name,email,password_hash,role) VALUES(?,?,?,?)",
                     ("Omar Employee", "employee@example.com", generate_password_hash("emp123"), "employee"))
    conn.commit(); conn.close()


def current_user():
    if 'user_id' not in session:
        return None
    conn = get_db()
    user = conn.execute("SELECT * FROM employees WHERE id=?", (session['user_id'],)).fetchone()
    conn.close()
    return user

@app.before_request
def setup():
    init_db()

@app.route('/', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip().lower()
        password = request.form['password']
        conn = get_db()
        user = conn.execute("SELECT * FROM employees WHERE email=?", (email,)).fetchone()
        conn.close()
        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['role'] = user['role']
            return redirect(url_for('dashboard'))
        flash('Invalid email or password')
    return render_template('login.html')

@app.route('/dashboard')
def dashboard():
    user = current_user()
    if not user: return redirect(url_for('login'))
    conn = get_db()
    if user['role'] == 'admin':
        employees = conn.execute("SELECT id,name,email,role FROM employees ORDER BY id").fetchall()
        records = conn.execute("""SELECT tr.*, e.name FROM time_records tr JOIN employees e ON e.id=tr.employee_id
                                  ORDER BY tr.id DESC LIMIT 20""").fetchall()
        conn.close()
        return render_template('admin_dashboard.html', user=user, employees=employees, records=records)
    open_record = conn.execute("SELECT * FROM time_records WHERE employee_id=? AND check_out IS NULL", (user['id'],)).fetchone()
    records = conn.execute("SELECT * FROM time_records WHERE employee_id=? ORDER BY id DESC LIMIT 10", (user['id'],)).fetchall()
    total = conn.execute("SELECT COALESCE(SUM(total_hours),0) AS h FROM time_records WHERE employee_id=?", (user['id'],)).fetchone()['h']
    conn.close()
    return render_template('employee_dashboard.html', user=user, open_record=open_record, records=records, total=round(total,2))

@app.route('/checkin')
def checkin():
    user = current_user()
    if not user: return redirect(url_for('login'))
    now = datetime.now()
    conn=get_db()
    open_record = conn.execute("SELECT id FROM time_records WHERE employee_id=? AND check_out IS NULL", (user['id'],)).fetchone()
    if not open_record:
        conn.execute("INSERT INTO time_records(employee_id, check_in, work_date) VALUES(?,?,?)",
                     (user['id'], now.isoformat(timespec='seconds'), now.date().isoformat()))
        conn.commit()
    conn.close()
    return redirect(url_for('dashboard'))

@app.route('/checkout')
def checkout():
    user = current_user()
    if not user: return redirect(url_for('login'))
    now = datetime.now()
    conn=get_db()
    record = conn.execute("SELECT * FROM time_records WHERE employee_id=? AND check_out IS NULL", (user['id'],)).fetchone()
    if record:
        start = datetime.fromisoformat(record['check_in'])
        hours = round((now-start).total_seconds()/3600, 2)
        conn.execute("UPDATE time_records SET check_out=?, total_hours=? WHERE id=?", (now.isoformat(timespec='seconds'), hours, record['id']))
        conn.commit()
    conn.close()
    return redirect(url_for('dashboard'))

@app.route('/add_employee', methods=['POST'])
def add_employee():
    user=current_user()
    if not user or user['role']!='admin': return redirect(url_for('login'))
    conn=get_db()
    try:
        conn.execute("INSERT INTO employees(name,email,password_hash,role) VALUES(?,?,?,?)",
                     (request.form['name'], request.form['email'].lower(), generate_password_hash(request.form['password']), request.form['role']))
        conn.commit()
    except sqlite3.IntegrityError:
        flash('Email already exists')
    conn.close()
    return redirect(url_for('dashboard'))

@app.route('/reports')
def reports():
    user=current_user()
    if not user or user['role']!='admin': return redirect(url_for('login'))
    conn=get_db()
    report=conn.execute("""SELECT e.name, e.email, COUNT(tr.id) AS days, ROUND(COALESCE(SUM(tr.total_hours),0),2) AS hours
                         FROM employees e LEFT JOIN time_records tr ON e.id=tr.employee_id
                         WHERE e.role='employee'
                         GROUP BY e.id ORDER BY hours DESC""").fetchall()
    conn.close()
    return render_template('reports.html', user=user, report=report)

@app.route('/logout')
def logout():
    session.clear(); return redirect(url_for('login'))

if __name__ == '__main__':
    init_db()
    app.run(debug=True)
