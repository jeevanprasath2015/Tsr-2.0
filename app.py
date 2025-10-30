from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.security import generate_password_hash, check_password_hash
import json, os, datetime

app = Flask(__name__)
app.secret_key = "your_secret_key"

USER_FILE = "users.json"
CLASS_FILE = "class.json"
ATTEND_FILE = "attendance.json"

def load_data(file):
    if not os.path.exists(file):
        with open(file, "w") as f:
            json.dump({}, f)
    with open(file, "r") as f:
        return json.load(f)

def save_data(file, data):
    with open(file, "w") as f:
        json.dump(data, f, indent=2)

@app.route("/")
def start():
    return render_template("start.html")

@app.route("/teacher_login", methods=["GET", "POST"])
def teacher_login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        users = load_data(USER_FILE)
        if username in users and users[username]["role"] == "teacher" and check_password_hash(users[username]["password"], password):
            session["user"] = username
            session["role"] = "teacher"
            flash("Welcome Teacher!")
            return redirect(url_for("dashboard"))
        flash("Invalid credentials")
    return render_template("teacher_login.html")

@app.route("/student_login", methods=["GET", "POST"])
def student_login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        users = load_data(USER_FILE)
        if username in users and users[username]["role"] == "student" and check_password_hash(users[username]["password"], password):
            session["user"] = username
            session["role"] = "student"
            flash("Welcome Student!")
            return redirect(url_for("dashboard"))
        flash("Invalid credentials")
    return render_template("student_login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully!")
    return redirect(url_for("start"))

@app.route("/dashboard")
def dashboard():
    if "user" not in session:
        return redirect(url_for("start"))

    user = session["user"]
    role = session["role"]
    users = load_data(USER_FILE)
    classes = load_data(CLASS_FILE)
    attendance = load_data(ATTEND_FILE)

    # Auto-assign students to class if class_name missing by scanning classes
    if role == 'student' and users.get(user) and not users.get(user).get('class_name'):
        for cname, info in classes.items():
            if user in info.get('students', []):
                users[user]['class_name'] = cname
                save_data(USER_FILE, users)
                break

    data = {}
    if role == "teacher":
        # show teacher’s classes
        data = {c: info for c, info in classes.items() if info["teacher"] == user}
        for cname, info in data.items():
            # compute attendance percent and current status per student
            info.setdefault("attendance_percent", {})
            info.setdefault("status", {})
            class_records = attendance.get(cname, {})
            total_days = len(class_records)
            # determine latest date for status
            latest_date = None
            if class_records:
                try:
                    latest_date = sorted(class_records.keys())[-1]
                except Exception:
                    latest_date = None
            for s in info.get("students", []):
                # count present days robustly against multiple record shapes
                present_days = 0
                for rec in class_records.values():
                    pres = rec.get('present') if isinstance(rec, dict) else None
                    if isinstance(pres, list):
                        if s in pres:
                            present_days += 1
                    elif isinstance(pres, dict):
                        # mapping student->status
                        if pres.get(s) in ('present', 'Present', 'P', '1', True):
                            present_days += 1
                    elif isinstance(rec, list):
                        # record itself is a list of names
                        if s in rec:
                            present_days += 1
                    else:
                        # fallback: try string membership
                        try:
                            if pres and isinstance(pres, str) and s in pres:
                                present_days += 1
                        except Exception:
                            pass
                info["attendance_percent"][s] = round((present_days / total_days) * 100, 2) if total_days else 0
                if latest_date:
                    info["status"][s] = "Present" if s in class_records.get(latest_date, {}).get("present", []) else "Absent"
                else:
                    info["status"][s] = "N/A"
    else:
        # student view - be defensive if class_name missing
        class_name = users.get(user, {}).get("class_name")
        if not class_name:
                # Student exists but not assigned to a class yet
                # Don't flash a global message; show inline notice on dashboard
                data = {"class": "-", "percent": 0, "rep": "-", "message": "Your account is not assigned to any class. Contact your teacher."}
        else:
            cls = classes.get(class_name, {})
            class_records = attendance.get(class_name, {})
            total_days = len(class_records)
            present_days = 0
            for rec in class_records.values():
                pres = rec.get('present') if isinstance(rec, dict) else None
                if isinstance(pres, list):
                    if user in pres:
                        present_days += 1
                elif isinstance(pres, dict):
                    if pres.get(user) in ('present', 'Present', 'P', '1', True):
                        present_days += 1
                elif isinstance(rec, list):
                    if user in rec:
                        present_days += 1
                else:
                    try:
                        if pres and isinstance(pres, str) and user in pres:
                            present_days += 1
                    except Exception:
                        pass
            percent = round((present_days / total_days) * 100, 2) if total_days else 0
            # status for student (latest)
            latest_date = None
            if class_records:
                latest_date = sorted(class_records.keys())[-1]
            status = "N/A"
            if latest_date:
                status = "Present" if user in class_records.get(latest_date, {}).get("present", []) else "Absent"
            data = {"class": class_name, "percent": percent, "rep": cls.get("representative"), "status": status}

    return render_template("dashboard.html", role=role, username=user, data=data)

@app.route("/register_auth", methods=["GET", "POST"])
def register_auth():
    """Login page specifically for class registration"""
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        users = load_data(USER_FILE)
        
        if username in users and users[username]["role"] == "teacher" and check_password_hash(users[username]["password"], password):
            session["register_auth"] = username  # Special session key for registration
            flash(f"Welcome {username}! You can now register a class.")
            return redirect(url_for("register"))
            
        flash("Invalid teacher credentials")
    return render_template("register_login.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    # Check for register authorization
    if "register_auth" not in session:
        flash("Please login with teacher credentials to register a class")
        return redirect(url_for("register_auth"))
    
    # Load users for teacher selection dropdown
    users = load_data(USER_FILE)
    
    if request.method == "POST":
        class_name = request.form.get("class_name")
        teacher_name = request.form.get("teacher_name")
        representative = request.form.get("representative")

        users = load_data(USER_FILE)
        classes = load_data(CLASS_FILE)
        
        # Handle creation of a new teacher if requested
        if teacher_name == "__new__":
            new_tn = (request.form.get("new_teacher_username") or "").strip()
            new_tp = request.form.get("new_teacher_password") or ""
            new_phone = request.form.get("new_teacher_phone") or ""
            if not new_tn:
                flash("Please provide a username for the new teacher.")
                return render_template("register.html", users=users, authorizing_teacher=session.get("register_auth"))
            if new_tn in users:
                flash("That username already exists. Please select from the list instead.")
                return render_template("register.html", users=users, authorizing_teacher=session.get("register_auth"))
            users[new_tn] = {"password": generate_password_hash(new_tp or "teacher"), "role": "teacher", "phone": new_phone}
            teacher_name = new_tn
        else:
            # Validate teacher exists and is actually a teacher
            if not teacher_name or teacher_name not in users or users[teacher_name]["role"] != "teacher":
                flash("Please select a valid teacher!")
                return render_template("register.html", users=users, authorizing_teacher=session.get("register_auth"))

        # read repeated student fields
        usernames = request.form.getlist('student_username')
        passwords = request.form.getlist('student_password')
        phones = request.form.getlist('student_phone')
        rolls = request.form.getlist('student_roll')

        students = []
        for i, uname in enumerate(usernames):
            uname = (uname or '').strip()
            if not uname:
                continue
            pwd = (passwords[i] if i < len(passwords) else '') or 'student'
            phone = phones[i] if i < len(phones) else ''
            roll = rolls[i] if i < len(rolls) else ''
            students.append(uname)
            users[uname] = {"password": generate_password_hash(pwd), "role": "student", "class_name": class_name, "phone": phone, "rollno": roll}

        classes[class_name] = {
            "teacher": teacher_name,
            "authorized_by": session["register_auth"],  # Store who authorized the registration
            "representative": representative or "",
            "students": students
        }

        # persist users and classes
        save_data(USER_FILE, users)
        save_data(CLASS_FILE, classes)

        # ensure attendance and activities containers exist for the new class
        attendance = load_data(ATTEND_FILE)
        if class_name not in attendance:
            attendance[class_name] = {}
            save_data(ATTEND_FILE, attendance)

        activities = load_data('activities.json')
        # initialize structured activities storage if missing
        if class_name not in activities:
            activities[class_name] = {"activities": {}, "assignments": [], "projects": [], "reports": []}
            save_data('activities.json', activities)

        # Clear the registration authorization
        session.pop("register_auth", None)
        flash(f"Class registered successfully! Assigned to teacher: {teacher_name}")
        return redirect(url_for("dashboard"))

    return render_template("register.html", users=users, authorizing_teacher=session["register_auth"])

@app.route("/class_info/<class_name>", methods=["GET", "POST"])
def class_info(class_name):
    if "user" not in session:
        return redirect(url_for("start"))

    classes = load_data(CLASS_FILE)
    info = classes.get(class_name, {})

    users = load_data(USER_FILE)

    if request.method == "POST" and session["role"] == "teacher":
        # representative
        info["representative"] = request.form.get("representative", "")

        # existing students (hidden inputs named students_existing)
        existing = request.form.getlist("students_existing")
        updated_students = []
        for s in existing:
            updated_students.append(s)
            # fields names like passwords[username], phones[username], rolls[username]
            pw = request.form.get(f"passwords[{s}]")
            phone = request.form.get(f"phones[{s}]")
            roll = request.form.get(f"rolls[{s}]")
            if s in users:
                if pw:
                    users[s]["password"] = generate_password_hash(pw)
                if phone is not None:
                    users[s]["phone"] = phone
                if roll is not None:
                    users[s]["rollno"] = roll
            else:
                # create user if somehow missing
                users[s] = {"password": generate_password_hash(pw or "student"), "role": "student", "class_name": class_name}
                if phone:
                    users[s]["phone"] = phone
                if roll:
                    users[s]["rollno"] = roll

        # new students (comma-separated) and a default password field
        new_students = [x.strip() for x in request.form.get("new_students", "").split(",") if x.strip()]
        new_pw = request.form.get("new_student_pw")
        for s in new_students:
            if s in users:
                # update existing user's class
                users[s]["class_name"] = class_name
            else:
                users[s] = {"password": generate_password_hash(new_pw or "student"), "role": "student", "class_name": class_name}
            updated_students.append(s)

        info["students"] = updated_students
        classes[class_name] = info
        save_data(USER_FILE, users)
        save_data(CLASS_FILE, classes)
        flash("Class details updated!")
        return redirect(url_for("dashboard"))

    return render_template("class_info.html", info=info, role=session["role"], class_name=class_name, users=users)

@app.route("/change_password", methods=["GET", "POST"])
def change_password():
    if "user" not in session or session["role"] != "teacher":
        flash("Only teachers can change password.")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        users = load_data(USER_FILE)
        old = request.form["old"]
        new = request.form["new"]
        u = session["user"]

        if check_password_hash(users[u]["password"], old):
            users[u]["password"] = generate_password_hash(new)
            save_data(USER_FILE, users)
            flash("Password changed successfully!")
        else:
            flash("Old password incorrect!")

    return render_template("class_info.html", info={}, role="teacher")

@app.route("/attendance/<class_name>", methods=["GET", "POST"])
def attendance(class_name):
    if "user" not in session:
        return redirect(url_for("start"))

    classes = load_data(CLASS_FILE)
    attendance = load_data(ATTEND_FILE)
    today = datetime.date.today().isoformat()

    if request.method == "POST" and session["role"] == "teacher":
        present = request.form.getlist("present")
        attendance.setdefault(class_name, {})[today] = {"present": present}
        save_data(ATTEND_FILE, attendance)
        flash("Attendance saved!")
        return redirect(url_for("dashboard"))

    # prepare records with absent lists for template
    raw_records = attendance.get(class_name, {})
    students = classes.get(class_name, {}).get('students', [])
    records_processed = []
    for date in sorted(raw_records.keys()):
        present = raw_records.get(date, {}).get('present') or []
        absent = [s for s in students if s not in present]
        records_processed.append({"date": date, "present": present, "absent": absent})

    return render_template("attendance.html", role=session["role"], class_name=class_name, records=records_processed, info=classes.get(class_name, {}))


@app.route('/activities/<class_name>', methods=['GET', 'POST'])
def activities(class_name):
    if 'user' not in session:
        return redirect(url_for('start'))
    role = session['role']
    classes = load_data(CLASS_FILE)
    activities = load_data('activities.json')

    # ensure activities[class_name] exists and has structured sections
    class_acts = activities.setdefault(class_name, {}) if isinstance(activities, dict) else {}
    # initialize sections
    class_acts.setdefault('activities', {})
    class_acts.setdefault('assignments', [])
    class_acts.setdefault('projects', [])
    class_acts.setdefault('reports', [])

    if request.method == 'POST' and role == 'teacher':
        item_type = request.form.get('item_type', 'activity')
        title = request.form.get('title', '').strip()
        date = request.form.get('date')
        note = request.form.get('note', '').strip()
        if item_type == 'activity':
            # store as date->note
            class_acts['activities'][date] = note
        else:
            entry = {"title": title or '(no title)', "note": note, "submissions": []}
            if item_type == 'assignment':
                entry['due'] = date
                class_acts['assignments'].append(entry)
            elif item_type == 'project':
                entry['due'] = date
                class_acts['projects'].append(entry)
            elif item_type == 'report':
                entry['date'] = date
                class_acts['reports'].append(entry)

        activities[class_name] = class_acts
        save_data('activities.json', activities)
        flash('Activity saved')
        return redirect(url_for('activities', class_name=class_name))

    return render_template('activities.html', class_name=class_name, role=role, activities=class_acts)


@app.route('/activities/<class_name>/submit', methods=['POST'])
def activities_submit(class_name):
    if 'user' not in session:
        return redirect(url_for('start'))
    user = session['user']
    role = session['role']
    if role != 'student':
        flash('Only students can submit items')
        return redirect(url_for('activities', class_name=class_name))

    activities = load_data('activities.json')
    class_acts = activities.get(class_name, {})
    item_type = request.form.get('item_type')
    idx = int(request.form.get('index', -1))

    if not class_acts:
        flash('No such class activities')
        return redirect(url_for('activities', class_name=class_name))

    section = None
    if item_type == 'assignment':
        section = class_acts.get('assignments', [])
    elif item_type == 'project':
        section = class_acts.get('projects', [])
    elif item_type == 'report':
        section = class_acts.get('reports', [])
    else:
        flash('Unsupported item type')
        return redirect(url_for('activities', class_name=class_name))

    if idx < 0 or idx >= len(section):
        flash('Invalid item')
        return redirect(url_for('activities', class_name=class_name))

    entry = section[idx]
    entry.setdefault('submissions', [])
    if user not in entry['submissions']:
        entry['submissions'].append(user)
        activities[class_name] = class_acts
        save_data('activities.json', activities)
        flash('Submission recorded')
    else:
        flash('You already submitted')

    return redirect(url_for('activities', class_name=class_name))

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=5000, debug=True)
