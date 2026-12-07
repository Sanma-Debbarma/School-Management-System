from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory
from flask_bcrypt import Bcrypt
from pymongo import MongoClient
import os
from datetime import datetime
from werkzeug.utils import secure_filename
from bson.objectid import ObjectId
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY")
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

# Test Database Connection
try:
    client.admin.command("ping")
    print("MongoDB Connected Successfully!")
except Exception as e:
    print("MongoDB Connection Failed:", e)


app.config['UPLOAD_FOLDER'] = os.path.join('static', 'uploads', 'grades')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)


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
        username = request.form.get("username").strip()
        role = request.form.get("role")
        gender = request.form.get("gender")
        email = request.form.get("email").strip()
        password = request.form.get("password")
        phone = request.form.get("phone")

        error = False

        if "@" not in email or "." not in email:
            flash("Invalid email address.")
            error = True

        if len(password) < 8:
            flash("Password must be at least 8 characters long.")
            error = True

        if len(phone) != 10:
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
    return render_template('teacher.html')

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

    email = request.form.get("email").strip()
    phone = request.form.get("phone").strip()
    gender = request.form.get("gender")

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
    student_username = request.form.get('student_username')
    subject = request.form.get('subject')

    if file.filename == '':
        flash('No selected file')
        return redirect(url_for('assignments'))
        
    if file and file.filename.endswith('.pdf'):
        filename = secure_filename(file.filename)
        unique_filename = f"assignment_{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        file.save(filepath)
        
        assignments_collection.insert_one({
            "teacher_username": session["user"],
            "student_username": student_username,
            "subject": subject,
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
