from flask import Flask, render_template, request, redirect, url_for, send_file
import sqlite3
from datetime import datetime
import shutil
import pdfkit
from flask_mail import Mail, Message

app = Flask(__name__)

# ---------- Mail ----------
app.config.update(
    MAIL_SERVER='smtp.gmail.com',
    MAIL_PORT=587,
    MAIL_USE_TLS=True,
    MAIL_USERNAME='your_email@gmail.com',       # replace
    MAIL_PASSWORD='your_app_password'           # replace
)
mail = Mail(app)

# ---------- PDFKit ----------
config = pdfkit.configuration(
    wkhtmltopdf=r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe"  # update if needed
)

# ---------- DB ----------
def get_db():
    conn = sqlite3.connect("appointments.db")
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS bookings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            phone TEXT,
            email TEXT,
            department TEXT,
            date TEXT,
            time TEXT,
            admin TEXT,
            reason TEXT,
            active INTEGER DEFAULT 1
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS limits(
            department TEXT PRIMARY KEY,
            max_per_day INTEGER
        )
    ''')
    conn.commit()
    return conn, cursor

# ---------- Index / Patient Booking ----------
@app.route("/", methods=["GET", "POST"])
def index():
    conn, cursor = get_db()
    cursor.execute("SELECT department FROM limits")
    departments = [d[0] for d in cursor.fetchall()]

    # Build fully booked slots dictionary
    cursor.execute("SELECT department, date, time, COUNT(*) FROM bookings WHERE active=1 GROUP BY department,date,time")
    bookings_count = cursor.fetchall()
    cursor.execute("SELECT department, max_per_day FROM limits")
    dept_limits = {d[0]: d[1] for d in cursor.fetchall()}
    full_slots = {}
    for dept, date, time, count in bookings_count:
        if dept in dept_limits and count >= dept_limits[dept]:
            full_slots[(dept, date, time)] = True

    if request.method=="POST":
        name = request.form["name"]
        phone = request.form["phone"]
        email = request.form["email"]
        department = request.form["department"]
        date = request.form["date"]
        time = request.form["time"]

        if full_slots.get((department, date, time)):
            conn.close()
            return "<h3>Selected time is fully booked! Choose another slot.</h3>"

        cursor.execute("INSERT INTO bookings(name, phone, email, department, date, time) VALUES (?,?,?,?,?,?)",
                       (name, phone, email, department, date, time))
        conn.commit()
        conn.close()
        send_booking_email(email, department, date, time)
        return "<h3>Booking successful!</h3>"

    conn.close()
    return render_template("index.html", departments=departments, full_slots=full_slots)

# ---------- Admin ----------
@app.route("/admin")
def admin():
    conn, cursor = get_db()
    cursor.execute("SELECT * FROM limits")
    limits = cursor.fetchall()

    query = "SELECT * FROM bookings WHERE 1=1"
    params = []
    search_name = request.args.get("search_name")
    search_phone = request.args.get("search_phone")
    search_dept = request.args.get("search_dept")
    search_status = request.args.get("search_status")
    if search_name:
        query += " AND name LIKE ?"; params.append(f"%{search_name}%")
    if search_phone:
        query += " AND phone LIKE ?"; params.append(f"%{search_phone}%")
    if search_dept:
        query += " AND department=?"; params.append(search_dept)
    if search_status=="active": query += " AND active=1"
    elif search_status=="canceled": query += " AND active=0"

    query += " ORDER BY department, date, time"
    cursor.execute(query, tuple(params))
    bookings = cursor.fetchall()
    conn.close()
    return render_template("admin.html", bookings=bookings, limits=limits)

@app.route("/set_limit", methods=["POST"])
def set_limit():
    department = request.form["department"]
    max_per_day = int(request.form["max_per_day"])
    conn, cursor = get_db()
    cursor.execute("INSERT OR REPLACE INTO limits(department, max_per_day) VALUES(?,?)",
                   (department, max_per_day))
    conn.commit()
    conn.close()
    return redirect("/admin")

@app.route("/cancel/<int:id>", methods=["POST"])
def cancel(id):
    admin = request.form["admin_name"]
    reason = request.form["reason"]
    conn, cursor = get_db()
    cursor.execute("UPDATE bookings SET active=0, admin=?, reason=? WHERE id=?",
                   (admin, reason, id))
    conn.commit()
    cursor.execute("SELECT email, department, date, time FROM bookings WHERE id=?", (id,))
    row = cursor.fetchone()
    conn.close()
    send_cancel_email(row[0], row[1], row[2], row[3], admin, reason)
    return redirect("/admin")

@app.route("/backup_db")
def backup_db():
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = f"backup_appointments_{timestamp}.db"
    shutil.copy("appointments.db", backup_file)
    return f"<h3>Database backed up as {backup_file}</h3><a href='/admin'>Back</a>"

@app.route("/restore_db", methods=["POST"])
def restore_db():
    backup_file = request.form["backup_file"]
    shutil.copy(backup_file, "appointments.db")
    return f"<h3>Database restored from {backup_file}</h3><a href='/admin'>Back</a>"

@app.route("/export_pdf_department")
def export_pdf_department():
    department = request.args.get("department")
    conn, cursor = get_db()
    if department=="All":
        cursor.execute("SELECT * FROM bookings ORDER BY department,date,time")
    else:
        cursor.execute("SELECT * FROM bookings WHERE department=? ORDER BY date,time", (department,))
    bookings = cursor.fetchall()
    conn.close()
    rendered = render_template("pdf_template.html", bookings=bookings)
    pdf_file = f"appointments_{department}.pdf"
    pdfkit.from_string(rendered, pdf_file, configuration=config)
    return send_file(pdf_file, as_attachment=True)

# ---------- Email ----------
def send_booking_email(email, department, date, time):
    msg = Message(subject="Appointment Confirmation", sender=app.config['MAIL_USERNAME'], recipients=[email])
    msg.body = f"Your appointment in {department} is confirmed for {date} at {time}."
    mail.send(msg)

def send_cancel_email(email, department, date, time, admin, reason):
    msg = Message(subject="Appointment Canceled", sender=app.config['MAIL_USERNAME'], recipients=[email])
    msg.body = f"Your appointment in {department} on {date} at {time} was canceled by {admin}.\nReason: {reason}"
    mail.send(msg)

# ---------- Run app ----------
if __name__=="__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
