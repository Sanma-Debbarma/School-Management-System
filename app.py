from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory
from flask_bcrypt import Bcrypt
from pymongo import MongoClient
import os
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from bson.objectid import ObjectId
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

app = Flask(__name__)
app.config['SECRET_KEY'] = 'school-management-secret-key-2026'
bcrypt = Bcrypt(app)


# MongoDB Connection

USE_MOCK_DB = os.getenv("USE_MOCK_DB", "false").lower() == "true"

if USE_MOCK_DB:
    import mongomock
    client = mongomock.MongoClient()
    print("Mock Database Connected")
else:
    mongo_uri = os.getenv("MONGO_URL")

    if not mongo_uri:
        raise ValueError("MONGO_URL not found in .env file")

    client = MongoClient(
        mongo_uri,
        serverSelectionTimeoutMS=5000
    )
    print("MongoDB Atlas Connected")

db = client["school_MS"]

users = db["users"]
grades_collection = db["grades"]
assignments_collection = db["assignments"]
attendance_collection = db["attendance"]
teacher_tasks_collection = db["teacher_tasks"]
homework_assignments = db["homework_assignments"]
homework_submissions = db["homework_submissions"]
performance_records = db["performance_records"]
notifications_collection = db["notifications"]
substitute_requests = db["substitute_requests"]
lesson_plans = db["lesson_plans"]


def require_teacher():
    if "user" not in session:
        return False
    return session.get("role") == "teacher"


def get_object_or_404(collection, record_id, ownership_field=None):
    try:
        query = {"_id": ObjectId(record_id)}
        if ownership_field:
            query[ownership_field] = session["user"]
        return collection.find_one(query)
    except Exception:
        return None


def valid_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


def safe_notification(username, title, message, notification_type="info", link=None):
    notifications_collection.insert_one({
        "username": username,
        "title": title,
        "message": message,
        "type": notification_type,
        "link": link,
        "read": False,
        "created_at": datetime.now()
    })

# Test Database Connection
try:
    client.admin.command("ping")
    print("MongoDB Connected Successfully!")
except Exception as e:
    print("MongoDB Connection Failed:", e)


app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads', 'grades')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)


@app.context_processor
def inject_teacher_navigation():
    if session.get("role") == "teacher":
        unread_count = notifications_collection.count_documents({
            "username": session["user"],
            "read": False
        })
        recent_notifications = list(notifications_collection.find({
            "username": session["user"]
        }).sort("created_at", -1).limit(4))
        return {
            "teacher_unread_count": unread_count,
            "teacher_recent_notifications": recent_notifications
        }
    return {"teacher_unread_count": 0, "teacher_recent_notifications": []}


@app.route('/', methods = ["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        
        user = users.find_one({"username": username})

        if user and bcrypt.check_password_hash(user["password"], password):
            session["user"] = username
            session['user_id'] = str(user['_id'])
            session["role"] = user["role"]   # IMPORTANT

            #  Role ke hisaab se redirect
            if user["role"] == "admin":
                return redirect(url_for("admin"))
            elif user["role"] == "student":
                return redirect(url_for("student"))
            elif user["role"] == "teacher":
                return redirect(url_for("teacher"))
        else:
            flash("Invalid username or password.")
    return render_template('login.html')

@app.route('/register', methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        role = (request.form.get("role") or "").strip()
        gender = (request.form.get("gender") or "").strip()
        email = (request.form.get("email") or "").strip()
        password = request.form.get("password") or ""
        phone = (request.form.get("phone") or "").strip()
        standard = request.form.get("standard", "").strip()

        error = False

        if not username:
            flash("Username is required.")
            error = True

        if role not in ["student", "teacher", "admin"]:
            flash("Invalid role.")
            error = True

        if role == "student" and standard not in {str(value) for value in range(1, 13)}:
            flash("Select a standard from 1 to 12.")
            error = True

        if gender not in ["male", "female"]:
            flash("Invalid gender.")
            error = True

        if "@" not in email or "." not in email:
            flash("Invalid email address.")
            error = True

        if len(password) < 8:
            flash("Password must be at least 8 characters long.")
            error = True

        if len(phone) != 10 or not phone.isdigit():
            flash("Phone number must be 10 digits long.")
            error = True

        if users.find_one({"username": username}):
            flash("Username already exists")
            error = True

        if users.find_one({"email": email}):
            flash("Email already exists")
            error = True

        if users.find_one({"phone": phone}):
            flash("Phone already exists")
            error = True

        if error:
            return redirect(url_for("register"))

        hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')

        data = {
            "username": username,
            "role": role,
            "gender": gender,
            "email": email,
            "password": hashed_password,
            "phone": phone
        }
        if role == "student":
            data["standard"] = int(standard)

        users.insert_one(data)
        flash("Registration successful!")
        return redirect(url_for("login"))

    return render_template('register.html')

@app.route('/admin')
def admin():
    if "user" not in session or session.get("role") != "admin":
        return redirect (url_for("login"))
    return render_template('admin.html')

@app.route('/student')
def student():
    if "user" not in session or session.get("role") != "student":
        return redirect (url_for("login"))
        
    user_data = users.find_one({"username": session["user"]})
    
    student_username = session["user"]
    
    # Calculate overall attendance
    total_classes = attendance_collection.count_documents({"student_username": student_username})
    present_classes = attendance_collection.count_documents({
        "student_username": student_username, 
        "status": {"$in": ["Present", "Late"]}
    })
    
    if total_classes > 0:
        attendance_percentage = round((present_classes / total_classes) * 100)
    else:
        attendance_percentage = 100
        
    # Calculate monthly attendance for the chart
    student_attendance_records = list(attendance_collection.find({"student_username": student_username}))
    monthly_data = {str(i).zfill(2): {"total": 0, "present": 0} for i in range(1, 13)}
    
    for record in student_attendance_records:
        date_str = record.get("date", "")
        if len(date_str) >= 7:
            month = date_str[5:7]
            if month in monthly_data:
                monthly_data[month]["total"] += 1
                if record.get("status") in ["Present", "Late"]:
                    monthly_data[month]["present"] += 1
                    
    monthly_percentages = []
    for i in range(1, 13):
        month_str = str(i).zfill(2)
        total = monthly_data[month_str]["total"]
        present = monthly_data[month_str]["present"]
        if total > 0:
            monthly_percentages.append(round((present / total) * 100))
        else:
            monthly_percentages.append(0)
            
    return render_template('student.html', user=user_data, attendance_percentage=attendance_percentage, total_classes=total_classes, monthly_percentages=monthly_percentages)

@app.route('/teacher')
def teacher():
    if "user" not in session or session.get("role") != "teacher":
        return redirect (url_for("login"))
    user_data = users.find_one({"username": session["user"]})
    student_accounts = list(users.find({"role": "student"}, {"standard": 1}))
    total_students = len(student_accounts)
    standard_counts = {str(standard): 0 for standard in range(1, 13)}
    standard_counts["unassigned"] = 0
    for student in student_accounts:
        standard = str(student.get("standard", ""))
        if standard in standard_counts and standard != "unassigned":
            standard_counts[standard] += 1
        else:
            standard_counts["unassigned"] += 1

    pending_grading = grades_collection.count_documents({"teacher_username": session["user"], "status": "pending"})
    if pending_grading == 0:
        pending_grading = assignments_collection.count_documents({"teacher_username": session["user"]})

    today = datetime.now()
    today_str = today.strftime("%Y-%m-%d")
    today_attendance = list(attendance_collection.find({
        "marked_by": session["user"],
        "date": today_str
    }))
    present_today = sum(1 for record in today_attendance if record.get("status") == "Present")
    attendance_percentage = round((present_today / len(today_attendance) * 100)) if today_attendance else 92

    attention_records = list(attendance_collection.find({
        "marked_by": session["user"],
        "status": {"$in": ["Absent", "Late"]}
    }).sort("date", -1).limit(5))

    recent_submissions = []
    for assignment in assignments_collection.find({"teacher_username": session["user"]}).sort("upload_date", -1).limit(5):
        assignment["dashboard_type"] = "Assignment"
        recent_submissions.append(assignment)
    for grade in grades_collection.find({"teacher_username": session["user"]}).sort("upload_date", -1).limit(5):
        grade["dashboard_type"] = "Grade report"
        recent_submissions.append(grade)
    recent_submissions.sort(key=lambda item: item.get("upload_date") or datetime.min, reverse=True)
    recent_submissions = recent_submissions[:5]

    now = datetime.now()
    upcoming_tasks = list(teacher_tasks_collection.find({
        "teacher_username": session["user"],
        "status": {"$ne": "completed"},
        "deadline": {"$gte": now.strftime("%Y-%m-%d")}
    }).sort("deadline", 1).limit(5))
    upcoming_lessons = list(lesson_plans.find({
        "teacher_username": session["user"],
        "lesson_date": {"$gte": now.strftime("%Y-%m-%d")}
    }).sort("lesson_date", 1).limit(5))
    upcoming_deadline = (now + timedelta(days=3)).strftime("%Y-%m-%d")
    deadline_tasks = list(teacher_tasks_collection.find({
        "teacher_username": session["user"],
        "status": {"$ne": "completed"},
        "deadline": {"$gte": now.strftime("%Y-%m-%d"), "$lte": upcoming_deadline}
    }))
    for task in deadline_tasks:
        exists = notifications_collection.find_one({
            "username": session["user"],
            "title": "Upcoming deadline",
            "message": f"{task['title']} is due on {task['deadline']}."
        })
        if not exists:
            safe_notification(
                session["user"],
                "Upcoming deadline",
                f"{task['title']} is due on {task['deadline']}.",
                "deadline",
                url_for("teacher_tasks")
            )
    unread_notifications = notifications_collection.count_documents({
        "username": session["user"],
        "read": False
    })
    notifications = list(notifications_collection.find({
        "username": session["user"]
    }).sort("created_at", -1).limit(5))

    dashboard_data = {
        "total_students": total_students,
        "standard_counts": standard_counts,
        "pending_grading": pending_grading,
        "attendance_percentage": attendance_percentage,
        "today_marked": len(today_attendance),
        "assignment_count": assignments_collection.count_documents({"teacher_username": session["user"]}),
        "grade_count": grades_collection.count_documents({"teacher_username": session["user"]}),
        "homework_count": homework_assignments.count_documents({"teacher_username": session["user"]}),
        "pending_tasks": teacher_tasks_collection.count_documents({"teacher_username": session["user"], "status": {"$ne": "completed"}}),
        "unread_notifications": unread_notifications,
        "recent_submissions": recent_submissions,
        "attention_records": attention_records,
        "upcoming_tasks": upcoming_tasks,
        "upcoming_lessons": upcoming_lessons,
        "notifications": notifications,
        "date": today.strftime("%A, %d %B"),
    }
    return render_template('teacher.html', user=user_data, dashboard=dashboard_data)


@app.route('/teacher/students')
def teacher_students():
    if not require_teacher():
        return redirect(url_for("login"))

    all_students = list(users.find({"role": "student"}).sort("username", 1))
    standard_options = [str(value) for value in range(1, 13)]
    selected_standard = request.args.get("standard", "all")
    if selected_standard not in ["all", "unassigned"] + standard_options:
        selected_standard = "all"

    standard_counts = {value: 0 for value in standard_options}
    standard_counts["unassigned"] = 0
    for student in all_students:
        standard = str(student.get("standard", ""))
        if standard in standard_counts and standard != "unassigned":
            standard_counts[standard] += 1
        else:
            standard_counts["unassigned"] += 1

    if selected_standard == "all":
        students = all_students
    elif selected_standard == "unassigned":
        students = [student for student in all_students if str(student.get("standard", "")) not in standard_options]
    else:
        students = [student for student in all_students if str(student.get("standard", "")) == selected_standard]

    student_usernames = [student["username"] for student in students]
    attendance_by_student = {
        username: {"total": 0, "attended": 0}
        for username in student_usernames
    }

    if student_usernames:
        attendance_records = attendance_collection.find({
            "student_username": {"$in": student_usernames}
        })
        for record in attendance_records:
            student_attendance = attendance_by_student.get(record.get("student_username"))
            if student_attendance is None:
                continue
            student_attendance["total"] += 1
            if record.get("status") in ["Present", "Late"]:
                student_attendance["attended"] += 1

    for student in students:
        attendance = attendance_by_student[student["username"]]
        attendance["percentage"] = (
            round(attendance["attended"] / attendance["total"] * 100)
            if attendance["total"] else None
        )
        student["attendance_summary"] = attendance

    user_data = users.find_one({"username": session["user"]})
    return render_template(
        'teacher_students.html',
        user=user_data,
        students=students,
        attendance_record_count=sum(item["total"] for item in attendance_by_student.values()),
        total_student_count=len(all_students),
        selected_standard=selected_standard,
        standard_counts=standard_counts
    )


# ---------------------------------------------------------------------------
# Teacher modules
# ---------------------------------------------------------------------------
@app.route('/teacher/tasks', methods=['GET', 'POST'])
def teacher_tasks():
    if not require_teacher():
        return redirect(url_for("login"))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        description = request.form.get('description', '').strip()
        deadline = request.form.get('deadline', '').strip()
        priority = request.form.get('priority', '').strip().lower()

        if not title or not deadline or priority not in ['low', 'medium', 'high']:
            flash('Task title, deadline and priority are required.')
            return redirect(url_for('teacher_tasks'))
        if not valid_date(deadline):
            flash('Enter a valid task deadline.')
            return redirect(url_for('teacher_tasks'))

        teacher_tasks_collection.insert_one({
            "teacher_username": session["user"],
            "title": title,
            "description": description,
            "deadline": deadline,
            "priority": priority,
            "status": "pending",
            "created_at": datetime.now(),
            "updated_at": datetime.now()
        })
        flash('Task created successfully!')
        return redirect(url_for('teacher_tasks'))

    today = datetime.now().strftime('%Y-%m-%d')
    tasks = list(teacher_tasks_collection.find({"teacher_username": session["user"]}).sort([("status", 1), ("deadline", 1)]))
    for task in tasks:
        if task.get("status") != "completed" and task.get("deadline", "") < today:
            task["display_status"] = "overdue"
        else:
            task["display_status"] = task.get("status", "pending")
    user_data = users.find_one({"username": session["user"]})
    return render_template('teacher_tasks.html', user=user_data, tasks=tasks)


@app.route('/teacher/tasks/edit/<task_id>', methods=['POST'])
def edit_teacher_task(task_id):
    if not require_teacher():
        return redirect(url_for("login"))
    task = get_object_or_404(teacher_tasks_collection, task_id, "teacher_username")
    if not task:
        flash('Task not found.')
        return redirect(url_for('teacher_tasks'))

    title = request.form.get('title', '').strip()
    description = request.form.get('description', '').strip()
    deadline = request.form.get('deadline', '').strip()
    priority = request.form.get('priority', '').strip().lower()
    status = request.form.get('status', '').strip().lower()

    if not title or not valid_date(deadline) or priority not in ['low', 'medium', 'high'] or status not in ['pending', 'completed']:
        flash('Invalid task details.')
        return redirect(url_for('teacher_tasks'))

    teacher_tasks_collection.update_one({"_id": task["_id"]}, {"$set": {
        "title": title,
        "description": description,
        "deadline": deadline,
        "priority": priority,
        "status": status,
        "updated_at": datetime.now()
    }})
    flash('Task updated successfully!')
    return redirect(url_for('teacher_tasks'))


@app.route('/teacher/tasks/delete/<task_id>', methods=['POST'])
def delete_teacher_task(task_id):
    if not require_teacher():
        return redirect(url_for("login"))
    task = get_object_or_404(teacher_tasks_collection, task_id, "teacher_username")
    if not task:
        flash('Task not found.')
        return redirect(url_for('teacher_tasks'))
    teacher_tasks_collection.delete_one({"_id": task["_id"]})
    flash('Task deleted successfully!')
    return redirect(url_for('teacher_tasks'))


@app.route('/teacher/homework', methods=['GET', 'POST'])
def teacher_homework():
    if not require_teacher():
        return redirect(url_for("login"))

    if request.method == 'POST':
        title = request.form.get('title', '').strip()
        subject = request.form.get('subject', '').strip()
        class_name = request.form.get('class_name', '').strip()
        deadline = request.form.get('deadline', '').strip()
        instructions = request.form.get('instructions', '').strip()
        if not title or not subject or not class_name or not valid_date(deadline):
            flash('Title, subject, class and deadline are required.')
            return redirect(url_for('teacher_homework'))

        homework_assignments.insert_one({
            "teacher_username": session["user"],
            "title": title,
            "subject": subject,
            "class_name": class_name,
            "deadline": deadline,
            "instructions": instructions,
            "status": "published",
            "created_at": datetime.now(),
            "updated_at": datetime.now()
        })
        flash('Homework assignment published!')
        return redirect(url_for('teacher_homework'))

    assignments = list(homework_assignments.find({"teacher_username": session["user"]}).sort("created_at", -1))
    submissions = list(homework_submissions.find({"teacher_username": session["user"]}).sort("submitted_at", -1))
    for assignment in assignments:
        assignment["submission_count"] = sum(1 for item in submissions if item.get("assignment_id") == str(assignment["_id"]))
        assignment["pending_count"] = max(0, users.count_documents({"role": "student"}) - assignment["submission_count"])
    user_data = users.find_one({"username": session["user"]})
    return render_template('teacher_homework.html', user=user_data, assignments=assignments, submissions=submissions)


@app.route('/teacher/homework/delete/<assignment_id>', methods=['POST'])
def delete_homework(assignment_id):
    if not require_teacher():
        return redirect(url_for("login"))
    assignment = get_object_or_404(homework_assignments, assignment_id, "teacher_username")
    if not assignment:
        flash('Homework assignment not found.')
        return redirect(url_for('teacher_homework'))
    homework_assignments.delete_one({"_id": assignment["_id"]})
    homework_submissions.delete_many({"assignment_id": assignment_id})
    flash('Homework assignment deleted.')
    return redirect(url_for('teacher_homework'))


@app.route('/teacher/homework/submission/<submission_id>/feedback', methods=['POST'])
def homework_feedback(submission_id):
    if not require_teacher():
        return redirect(url_for("login"))
    submission = get_object_or_404(homework_submissions, submission_id, "teacher_username")
    if not submission:
        flash('Submission not found.')
        return redirect(url_for('teacher_homework'))
    feedback = request.form.get('feedback', '').strip()
    marks = request.form.get('marks', '').strip()
    if len(feedback) > 2000:
        flash('Feedback cannot exceed 2000 characters.')
        return redirect(url_for('teacher_homework'))
    try:
        marks_value = int(marks) if marks else None
        if marks_value is not None and (marks_value < 0 or marks_value > 100):
            raise ValueError
    except ValueError:
        flash('Marks must be between 0 and 100.')
        return redirect(url_for('teacher_homework'))
    homework_submissions.update_one({"_id": submission["_id"]}, {"$set": {
        "feedback": feedback,
        "marks": marks_value,
        "review_status": "reviewed",
        "reviewed_at": datetime.now()
    }})
    flash('Submission feedback saved.')
    return redirect(url_for('teacher_homework'))


@app.route('/teacher/performance', methods=['GET', 'POST'])
def teacher_performance():
    if not require_teacher():
        return redirect(url_for("login"))

    if request.method == 'POST':
        student_username = request.form.get('student_username', '').strip()
        subject = request.form.get('subject', '').strip()
        marks = request.form.get('marks', '').strip()
        max_marks = request.form.get('max_marks', '').strip()
        term = request.form.get('term', '').strip()

        if not student_username or not subject or not term:
            flash('Student, subject and term are required.')
            return redirect(url_for('teacher_performance'))
        try:
            marks_value = float(marks)
            max_value = float(max_marks)
            if marks_value < 0 or max_value <= 0 or marks_value > max_value:
                raise ValueError
        except (TypeError, ValueError):
            flash('Marks must be valid and cannot exceed maximum marks.')
            return redirect(url_for('teacher_performance'))

        student = users.find_one({"username": student_username, "role": "student"})
        if not student:
            flash('Selected student was not found.')
            return redirect(url_for('teacher_performance'))

        percentage = round((marks_value / max_value) * 100, 2)
        performance_records.insert_one({
            "teacher_username": session["user"],
            "student_username": student_username,
            "subject": subject,
            "marks": marks_value,
            "max_marks": max_value,
            "percentage": percentage,
            "term": term,
            "created_at": datetime.now()
        })
        flash('Performance record added.')
        return redirect(url_for('teacher_performance'))

    students = list(users.find({"role": "student"}).sort("username", 1))
    records = list(performance_records.find({"teacher_username": session["user"]}).sort("created_at", -1))
    student_stats = {}
    subject_stats = {}
    for record in records:
        student = record["student_username"]
        subject = record["subject"]
        student_stats.setdefault(student, {"percentages": [], "marks": 0, "count": 0})
        student_stats[student]["percentages"].append(record["percentage"])
        student_stats[student]["marks"] += record["marks"]
        student_stats[student]["count"] += 1
        subject_stats.setdefault(subject, []).append(record["percentage"])

    analytics = []
    for student_username, values in student_stats.items():
        average = round(sum(values["percentages"]) / len(values["percentages"]), 2)
        attendance_records = list(attendance_collection.find({"student_username": student_username}))
        attended = sum(1 for item in attendance_records if item.get("status") in ["Present", "Late"])
        attendance_percentage = round((attended / len(attendance_records) * 100), 2) if attendance_records else 0
        analytics.append({
            "student_username": student_username,
            "average": average,
            "attendance": attendance_percentage,
            "support_needed": average < 50 or attendance_percentage < 75
        })

    subject_labels = list(subject_stats.keys())
    subject_percentages = [
        round(sum(subject_stats[subject]) / len(subject_stats[subject]), 2)
        for subject in subject_labels
    ]
    student_labels = [item["student_username"] for item in analytics]
    student_percentages = [item["average"] for item in analytics]
    user_data = users.find_one({"username": session["user"]})
    return render_template(
        'teacher_performance.html',
        user=user_data,
        students=students,
        records=records,
        analytics=analytics,
        subject_labels=subject_labels,
        subject_percentages=subject_percentages,
        student_labels=student_labels,
        student_percentages=student_percentages
    )


@app.route('/teacher/notifications')
def teacher_notifications():
    if not require_teacher():
        return redirect(url_for("login"))
    filter_name = request.args.get('filter', 'all')
    query = {"username": session["user"]}
    if filter_name == 'unread':
        query["read"] = False
    notifications = list(notifications_collection.find(query).sort("created_at", -1))
    unread_count = notifications_collection.count_documents({"username": session["user"], "read": False})
    user_data = users.find_one({"username": session["user"]})
    return render_template('teacher_notifications.html', user=user_data, notifications=notifications, unread_count=unread_count, filter_name=filter_name)


@app.route('/teacher/notifications/read/<notification_id>', methods=['POST'])
def mark_notification_read(notification_id):
    if not require_teacher():
        return redirect(url_for("login"))
    notification = get_object_or_404(notifications_collection, notification_id, "username")
    if not notification:
        flash('Notification not found.')
        return redirect(url_for('teacher_notifications'))
    notifications_collection.update_one({"_id": notification["_id"]}, {"$set": {"read": True}})
    return redirect(url_for('teacher_notifications'))


@app.route('/teacher/notifications/read-all', methods=['POST'])
def mark_notifications_read():
    if not require_teacher():
        return redirect(url_for("login"))
    notifications_collection.update_many({"username": session["user"]}, {"$set": {"read": True}})
    flash('All notifications marked as read.')
    return redirect(url_for('teacher_notifications'))


@app.route('/teacher/notifications/delete/<notification_id>', methods=['POST'])
def delete_notification(notification_id):
    if not require_teacher():
        return redirect(url_for("login"))
    notification = get_object_or_404(notifications_collection, notification_id, "username")
    if not notification:
        flash('Notification not found.')
        return redirect(url_for('teacher_notifications'))
    notifications_collection.delete_one({"_id": notification["_id"]})
    flash('Notification deleted.')
    return redirect(url_for('teacher_notifications'))


@app.route('/teacher/substitutes', methods=['GET', 'POST'])
def teacher_substitutes():
    if not require_teacher():
        return redirect(url_for("login"))

    if request.method == 'POST':
        class_name = request.form.get('class_name', '').strip()
        subject = request.form.get('subject', '').strip()
        substitute_date = request.form.get('substitute_date', '').strip()
        reason = request.form.get('reason', '').strip()
        if not class_name or not subject or not valid_date(substitute_date) or not reason:
            flash('Class, subject, date and reason are required.')
            return redirect(url_for('teacher_substitutes'))

        substitute_requests.insert_one({
            "requesting_teacher": session["user"],
            "class_name": class_name,
            "subject": subject,
            "substitute_date": substitute_date,
            "reason": reason,
            "status": "pending",
            "assigned_teacher": None,
            "created_at": datetime.now(),
            "updated_at": datetime.now()
        })
        safe_notification(
            "admin",
            "Substitute request submitted",
            f"{session['user']} requested a substitute for {subject}, class {class_name}.",
            "substitute",
            url_for('admin_substitutes')
        )
        flash('Substitute request submitted.')
        return redirect(url_for('teacher_substitutes'))

    requests = list(substitute_requests.find({"requesting_teacher": session["user"]}).sort("created_at", -1))
    user_data = users.find_one({"username": session["user"]})
    return render_template('teacher_substitutes.html', user=user_data, requests=requests)


@app.route('/admin/substitutes')
def admin_substitutes():
    if "user" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))
    requests = list(substitute_requests.find().sort("created_at", -1))
    teachers = list(users.find({"role": "teacher"}).sort("username", 1))
    user_data = users.find_one({"username": session["user"]})
    return render_template('admin_substitutes.html', user=user_data, requests=requests, teachers=teachers)


@app.route('/admin/substitutes/<request_id>/<action>', methods=['POST'])
def update_substitute_request(request_id, action):
    if "user" not in session or session.get("role") != "admin":
        return redirect(url_for("login"))
    if action not in ['approve', 'reject']:
        flash('Invalid substitute action.')
        return redirect(url_for('admin_substitutes'))
    request_record = get_object_or_404(substitute_requests, request_id)
    if not request_record:
        flash('Substitute request not found.')
        return redirect(url_for('admin_substitutes'))

    status = "approved" if action == "approve" else "rejected"
    assigned_teacher = request.form.get('assigned_teacher', '').strip() if action == "approve" else None
    if action == "approve" and not assigned_teacher:
        flash('Select a substitute teacher before approval.')
        return redirect(url_for('admin_substitutes'))
    if action == "approve" and not users.find_one({"username": assigned_teacher, "role": "teacher"}):
        flash('Selected substitute teacher is invalid.')
        return redirect(url_for('admin_substitutes'))

    substitute_requests.update_one({"_id": request_record["_id"]}, {"$set": {
        "status": status,
        "assigned_teacher": assigned_teacher,
        "updated_at": datetime.now()
    }})
    safe_notification(
        request_record["requesting_teacher"],
        f"Substitute request {status}",
        f"Your substitute request for {request_record['subject']} on {request_record['substitute_date']} was {status}.",
        "substitute",
        url_for('teacher_substitutes')
    )
    if assigned_teacher:
        safe_notification(
            assigned_teacher,
            "New substitute assignment",
            f"You were assigned {request_record['subject']}, class {request_record['class_name']} on {request_record['substitute_date']}.",
            "substitute",
            url_for('teacher_substitutes')
        )
    flash(f'Substitute request {status}.')
    return redirect(url_for('admin_substitutes'))


@app.route('/teacher/lesson-planner', methods=['GET', 'POST'])
def teacher_lesson_planner():
    if not require_teacher():
        return redirect(url_for("login"))

    if request.method == 'POST':
        lesson_date = request.form.get('lesson_date', '').strip()
        subject = request.form.get('subject', '').strip()
        class_name = request.form.get('class_name', '').strip()
        topic = request.form.get('topic', '').strip()
        objectives = request.form.get('objectives', '').strip()
        teaching_notes = request.form.get('teaching_notes', '').strip()
        learning_materials = request.form.get('learning_materials', '').strip()
        if not lesson_date or not valid_date(lesson_date) or not subject or not class_name or not topic:
            flash('Date, subject, class and topic are required.')
            return redirect(url_for('teacher_lesson_planner'))

        lesson_plans.insert_one({
            "teacher_username": session["user"],
            "lesson_date": lesson_date,
            "subject": subject,
            "class_name": class_name,
            "topic": topic,
            "objectives": objectives,
            "teaching_notes": teaching_notes,
            "learning_materials": learning_materials,
            "created_at": datetime.now(),
            "updated_at": datetime.now()
        })
        flash('Lesson plan created.')
        return redirect(url_for('teacher_lesson_planner'))

    plans = list(lesson_plans.find({"teacher_username": session["user"]}).sort("lesson_date", 1))
    today = datetime.now().strftime('%Y-%m-%d')
    month = request.args.get('month', datetime.now().strftime('%Y-%m'))
    lesson_calendar_entries = [
        {
            "lesson_date": plan.get("lesson_date", ""),
            "subject": plan.get("subject", ""),
            "topic": plan.get("topic", "")
        }
        for plan in plans
    ]
    user_data = users.find_one({"username": session["user"]})
    return render_template(
        'teacher_lessons.html',
        user=user_data,
        plans=plans,
        today=today,
        month=month,
        lesson_calendar_entries=lesson_calendar_entries
    )


@app.route('/teacher/lesson-planner/edit/<lesson_id>', methods=['POST'])
def edit_lesson_plan(lesson_id):
    if not require_teacher():
        return redirect(url_for("login"))
    lesson = get_object_or_404(lesson_plans, lesson_id, "teacher_username")
    if not lesson:
        flash('Lesson plan not found.')
        return redirect(url_for('teacher_lesson_planner'))

    lesson_date = request.form.get('lesson_date', '').strip()
    subject = request.form.get('subject', '').strip()
    class_name = request.form.get('class_name', '').strip()
    topic = request.form.get('topic', '').strip()
    objectives = request.form.get('objectives', '').strip()
    teaching_notes = request.form.get('teaching_notes', '').strip()
    learning_materials = request.form.get('learning_materials', '').strip()
    if not lesson_date or not valid_date(lesson_date) or not subject or not class_name or not topic:
        flash('Date, subject, class and topic are required.')
        return redirect(url_for('teacher_lesson_planner'))

    lesson_plans.update_one({"_id": lesson["_id"]}, {"$set": {
        "lesson_date": lesson_date,
        "subject": subject,
        "class_name": class_name,
        "topic": topic,
        "objectives": objectives,
        "teaching_notes": teaching_notes,
        "learning_materials": learning_materials,
        "updated_at": datetime.now()
    }})
    flash('Lesson plan updated.')
    return redirect(url_for('teacher_lesson_planner'))


@app.route('/teacher/lesson-planner/delete/<lesson_id>', methods=['POST'])
def delete_lesson_plan(lesson_id):
    if not require_teacher():
        return redirect(url_for("login"))
    lesson = get_object_or_404(lesson_plans, lesson_id, "teacher_username")
    if not lesson:
        flash('Lesson plan not found.')
        return redirect(url_for('teacher_lesson_planner'))
    lesson_plans.delete_one({"_id": lesson["_id"]})
    flash('Lesson plan deleted.')
    return redirect(url_for('teacher_lesson_planner'))

@app.route('/profile', strict_slashes=False)
def profile():
    if "user" not in session:
        return redirect(url_for("login"))
        
    user_data = users.find_one({"username": session["user"]})
    return render_template('profile.html', user=user_data)

@app.route('/profile/edit', methods=['POST'])
def edit_profile():
    if "user" not in session:
        return redirect(url_for("login"))

    email = (request.form.get("email") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    gender = (request.form.get("gender") or "").strip()

    error = False

    if "@" not in email or "." not in email:
        flash("Invalid email address.")
        error = True

    if len(phone) != 10:
        flash("Phone number must be 10 digits long.")
        error = True

    # Check if email or phone exists for other users
    current_user = users.find_one({"username": session["user"]})
    if email != current_user.get("email") and users.find_one({"email": email}):
        flash("Email already exists")
        error = True

    if phone != current_user.get("phone") and users.find_one({"phone": phone}):
        flash("Phone already exists")
        error = True

    if not error:
        users.update_one(
            {"username": session["user"]},
            {"$set": {"email": email, "phone": phone, "gender": gender}}
        )
        flash("Profile updated successfully!")

    return redirect(url_for("profile"))

@app.route('/grades', strict_slashes=False)
def grades():
    if "user" not in session:
        return redirect(url_for("login"))
        
    user_data = users.find_one({"username": session["user"]})
    
    if session.get("role") in ["teacher", "admin"]:
        students = list(users.find({"role": "student"}))
        teacher_grades = list(grades_collection.find({"teacher_username": session["user"]}).sort("upload_date", -1))
        return render_template('grades.html', user=user_data, students=students, uploaded_grades=teacher_grades)
    else:
        student_grades = list(grades_collection.find({"student_username": session["user"]}).sort("upload_date", -1))
        return render_template('grades.html', user=user_data, student_grades=student_grades)

@app.route('/grades/upload', methods=['POST'])
def upload_grade():
    if "user" not in session or session.get("role") not in ["teacher", "admin"]:
        return redirect(url_for("login"))

    if 'grade_file' not in request.files:
        flash('No file part')
        return redirect(url_for('grades'))
    
    file = request.files['grade_file']
    student_username = request.form.get('student_username')
    subject = request.form.get('subject')

    if file.filename == '':
        flash('No selected file')
        return redirect(url_for('grades'))
        
    if file and file.filename.endswith('.pdf'):
        filename = secure_filename(file.filename)
        unique_filename = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        file.save(filepath)
        
        grades_collection.insert_one({
            "teacher_username": session["user"],
            "student_username": student_username,
            "subject": subject,
            "filename": unique_filename,
            "original_filename": filename,
            "upload_date": datetime.now()
        })
        flash('Grade uploaded successfully!')
        return redirect(url_for('grades'))
    else:
        flash('Allowed file types are pdf only.')
        return redirect(url_for('grades'))

@app.route('/grades/download/<file_id>')
def download_grade(file_id):
    if "user" not in session:
        return redirect(url_for("login"))
    
    grade = grades_collection.find_one({"_id": ObjectId(file_id)})
    if not grade:
        flash("File not found")
        return redirect(url_for('grades'))
        
    return send_from_directory(app.config['UPLOAD_FOLDER'], grade['filename'], as_attachment=True, download_name=grade['original_filename'])

@app.route('/grades/view/<file_id>')
def view_grade(file_id):
    if "user" not in session:
        return redirect(url_for("login"))
        
    grade = grades_collection.find_one({"_id": ObjectId(file_id)})
    if not grade:
        flash("File not found")
        return redirect(url_for('grades'))
        
    return send_from_directory(app.config['UPLOAD_FOLDER'], grade['filename'])

@app.route('/assignments', strict_slashes=False)
def assignments():
    if "user" not in session:
        return redirect(url_for("login"))
        
    user_data = users.find_one({"username": session["user"]})
    
    if session.get("role") in ["teacher", "admin"]:
        students = list(users.find({"role": "student"}))
        teacher_assignments = list(assignments_collection.find({"teacher_username": session["user"]}).sort("upload_date", -1))
        return render_template('assignments.html', user=user_data, students=students, uploaded_assignments=teacher_assignments)
    else:
        student_assignments = list(assignments_collection.find({"student_username": session["user"]}).sort("upload_date", -1))
        return render_template('assignments.html', user=user_data, student_assignments=student_assignments)

@app.route('/assignments/upload', methods=['POST'])
def upload_assignment():
    if "user" not in session or session.get("role") not in ["teacher", "admin"]:
        return redirect(url_for("login"))

    if 'assignment_file' not in request.files:
        flash('No file part')
        return redirect(url_for('assignments'))
    
    file = request.files['assignment_file']
    student_username = request.form.get('student_username', '').strip()
    exam_type = request.form.get('exam_type', '').strip()
    class_name = request.form.get('class_name', '').strip()

    if file.filename == '':
        flash('No selected file')
        return redirect(url_for('assignments'))

    if not student_username or not exam_type or not class_name:
        flash('Select a student and enter the examination type and class.')
        return redirect(url_for('assignments'))

    student = users.find_one({"username": student_username, "role": "student"})
    if not student:
        flash('Selected student was not found.')
        return redirect(url_for('assignments'))

    if file.filename.lower().endswith('.pdf'):
        filename = secure_filename(file.filename)
        unique_filename = f"assignment_{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        file.save(filepath)
        
        assignments_collection.insert_one({
            "teacher_username": session["user"],
            "student_username": student_username,
            "subject": exam_type,
            "exam_type": exam_type,
            "class_name": class_name,
            "filename": unique_filename,
            "original_filename": filename,
            "upload_date": datetime.now()
        })
        flash('Assignment uploaded successfully!')
        return redirect(url_for('assignments'))
    else:
        flash('Allowed file types are pdf only.')
        return redirect(url_for('assignments'))

@app.route('/assignments/download/<file_id>')
def download_assignment(file_id):
    if "user" not in session:
        return redirect(url_for("login"))
    
    assignment = assignments_collection.find_one({"_id": ObjectId(file_id)})
    if not assignment:
        flash("File not found")
        return redirect(url_for('assignments'))
        
    return send_from_directory(app.config['UPLOAD_FOLDER'], assignment['filename'], as_attachment=True, download_name=assignment['original_filename'])

@app.route('/assignments/view/<file_id>')
def view_assignment(file_id):
    if "user" not in session:
        return redirect(url_for("login"))
        
    assignment = assignments_collection.find_one({"_id": ObjectId(file_id)})
    if not assignment:
        flash("File not found")
        return redirect(url_for('assignments'))
        
    return send_from_directory(app.config['UPLOAD_FOLDER'], assignment['filename'])

@app.route('/attendance', strict_slashes=False)
def attendance():
    if "user" not in session:
        return redirect(url_for("login"))
        
    user_data = users.find_one({"username": session["user"]})
    
    if session.get("role") in ["teacher", "admin"]:
        students = list(users.find({"role": "student"}))
        # Fetch all attendance records marked by this teacher, or all if admin? Let's just fetch recent ones for simplicity, or all for this teacher.
        if session.get("role") == "admin":
            recent_attendance = list(attendance_collection.find().sort("date", -1).limit(50))
        else:
            recent_attendance = list(attendance_collection.find({"marked_by": session["user"]}).sort("date", -1).limit(50))
        return render_template('attendance.html', user=user_data, students=students, recent_attendance=recent_attendance)
    else:
        student_attendance = list(attendance_collection.find({"student_username": session["user"]}).sort("date", -1))
        return render_template('attendance.html', user=user_data, student_attendance=student_attendance)

@app.route('/attendance/mark', methods=['POST'])
def mark_attendance():
    if "user" not in session or session.get("role") not in ["teacher", "admin"]:
        return redirect(url_for("login"))

    student_username = request.form.get('student_username')
    date_str = request.form.get('date')
    status = request.form.get('status')

    if not student_username or not date_str or not status:
        flash('All fields are required.')
        return redirect(url_for('attendance'))

    try:
        # Validate date format (YYYY-MM-DD)
        date_obj = datetime.strptime(date_str, '%Y-%m-%d')
    except ValueError:
        flash('Invalid date format.')
        return redirect(url_for('attendance'))

    # Check if attendance already marked for this student on this date
    existing = attendance_collection.find_one({
        "student_username": student_username,
        "date": date_str
    })

    if existing:
        attendance_collection.update_one(
            {"_id": existing["_id"]},
            {"$set": {"status": status, "marked_by": session["user"], "timestamp": datetime.now()}}
        )
        flash('Attendance updated successfully!')
    else:
        attendance_collection.insert_one({
            "student_username": student_username,
            "date": date_str,
            "status": status,
            "marked_by": session["user"],
            "timestamp": datetime.now()
        })
        flash('Attendance marked successfully!')

    return redirect(url_for('attendance'))

@app.route('/dashboard', strict_slashes=False)
def dashboard():
    if "user" not in session:
        return redirect(url_for("login"))
    
    role = session.get("role")
    if role == "admin":
        return redirect(url_for("admin"))
    elif role == "teacher":
        return redirect(url_for("teacher"))
    else:
        return redirect(url_for("student"))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

if __name__ == '__main__':
    app.run(debug=True, use_reloader=False)
