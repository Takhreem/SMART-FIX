from flask import Flask, render_template, request, redirect, url_for, session, g, flash, jsonify
import sqlite3
import random
import os
import io
import json
from dotenv import load_dotenv
from google import genai
from PIL import Image
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime

load_dotenv()
client = None
if os.getenv('GEMINI_API_KEY') and os.getenv('GEMINI_API_KEY') != "YOUR_GEMINI_API_KEY_HERE":
    client = genai.Client(api_key=os.getenv('GEMINI_API_KEY'))

app = Flask(__name__)
app.secret_key = 'super_secret_smart_fix_key_v2'
DATABASE = 'smartfix.db'

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db(drop=False):
    if drop and os.path.exists(DATABASE):
        try:
            os.remove(DATABASE)
        except:
            pass

    with app.app_context():
        db = get_db()
        db.execute('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                password TEXT NOT NULL,
                role TEXT NOT NULL,
                location TEXT,
                points INTEGER DEFAULT 0,
                email TEXT UNIQUE,
                rating REAL DEFAULT 0.0,
                tasks_completed INTEGER DEFAULT 0,
                total_tasks INTEGER DEFAULT 0,
                fast_responses INTEGER DEFAULT 0
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS issues (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                category TEXT NOT NULL,
                location TEXT NOT NULL,
                status TEXT DEFAULT 'Pending',
                image TEXT,
                user_id INTEGER NOT NULL,
                worker_id INTEGER,
                confidence INTEGER,
                completion_image TEXT,
                priority INTEGER DEFAULT 1,
                completion_time TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id),
                FOREIGN KEY (worker_id) REFERENCES users (id)
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS votes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                FOREIGN KEY (issue_id) REFERENCES issues (id),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
                worker_id INTEGER NOT NULL,
                status TEXT DEFAULT 'Assigned',
                assigned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                FOREIGN KEY (issue_id) REFERENCES issues (id),
                FOREIGN KEY (worker_id) REFERENCES users (id)
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                issue_id INTEGER NOT NULL,
                worker_id INTEGER NOT NULL,
                user_rating INTEGER NOT NULL,
                comments TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (issue_id) REFERENCES issues (id),
                FOREIGN KEY (worker_id) REFERENCES users (id)
            )
        ''')
        db.execute('''
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                message TEXT NOT NULL,
                is_read BOOLEAN DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        ''')
        db.commit()
        
        # Create dummy users for testing
        admin = db.execute("SELECT * FROM users WHERE role = 'admin'").fetchone()
        if not admin:
            db.execute("INSERT INTO users (username, role, email, password) VALUES (?, ?, ?, ?)",
                ("Admin", "admin", "admin@smartfix.com", generate_password_hash("admin123"))
            )
        users_count = db.execute("SELECT COUNT(*) as c FROM users").fetchone()['c']
        if users_count < 2:
            db.execute("INSERT INTO users (username, role, email, password, points) VALUES (?, ?, ?, ?, ?)",
                ("Top Citizen", "user", "citizen@smartfix.com", generate_password_hash("password"), 150)
            )
            db.execute("INSERT INTO users (username, role, email, password, location) VALUES (?, ?, ?, ?, ?)",
                ("City Fixer", "worker", "worker@smartfix.com", generate_password_hash("worker123"), "Central")
            )
        db.commit()

# --- Helpers ---
def create_notification(user_id, message):
    db = get_db()
    db.execute("INSERT INTO notifications (user_id, message) VALUES (?, ?)", (user_id, message))
    db.commit()

def is_logged_in():
    return 'user_id' in session

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/detect-category', methods=['POST'])
def detect_category():
    if 'image' not in request.files:
        return jsonify({"error": "No image uploaded"}), 400
    
    file = request.files['image']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
        
    try:
        img_bytes = file.read()
        file.seek(0)
        img_pil = Image.open(io.BytesIO(img_bytes))
        
        # Verify API Config
        api_key = os.getenv('GEMINI_API_KEY')
        if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE" or not client:
            return jsonify({"error": "Missing GEMINI_API_KEY in .env file! Please add it and restart the server."}), 500
            
        prompt_text = (
            "Analyze this image and classify the civic issue strictly into exactly one of these five categories: "
            "'Road (Pothole)', 'Waste (Garbage)', 'Electrical (Lighting)', 'Water Leak', 'Other / General'. "
            "Also predict a confidence integer between 0 and 100 based on how sure you are. "
            "Return the output strictly in JSON format matching this schema without any markdown code blocks: "
            "{\"category\": \"category_name_here\", \"confidence\": 95}"
        )
        
        try:
            response = client.models.generate_content(
                model='gemini-2.5-flash',
                contents=[prompt_text, img_pil]
            )
            resp_text = response.text.strip()
            if resp_text.startswith('```json'):
                resp_text = resp_text[7:]
            if resp_text.endswith('```'):
                resp_text = resp_text[:-3]
                
            data = json.loads(resp_text.strip())
            return jsonify({
                "category": data.get("category", "Other / General"), 
                "confidence": data.get("confidence", 80)
            })
        except Exception as api_err:
            print(f"Gemini API unavailable or crashed ({api_err}). Falling back to local Mock Heuristic...")
            # Fallback local logic to ensure app doesn't break
            lower_name = file.filename.lower()
            if any(k in lower_name for k in ['pothole', 'road', 'crack', 'street']):
                cat = 'Road (Pothole)'
            elif any(k in lower_name for k in ['garbage', 'trash', 'waste', 'dump', 'bin']):
                cat = 'Waste (Garbage)'
            elif any(k in lower_name for k in ['light', 'electric', 'wire', 'power']):
                cat = 'Electrical (Lighting)'
            elif any(k in lower_name for k in ['water', 'leak', 'pipe', 'drain', 'flood']):
                cat = 'Water Leak'
            else:
                cat = 'Other / General'
            return jsonify({"category": cat, "confidence": 75})
            
    except Exception as e:
        print(f"Server error during AI detection: {e}")
        return jsonify({"error": str(e)}), 500

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        db = get_db()
        user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['role'] = user['role']
            session['username'] = user['username']
            
            if user['role'] == 'admin': return redirect(url_for('admin_dashboard'))
            elif user['role'] == 'worker': return redirect(url_for('worker_dashboard'))
            else: return redirect(url_for('user_dashboard'))
        else:
            flash('Invalid email or password', 'error')
            
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form['name']
        email = request.form['email']
        password = generate_password_hash(request.form['password'])
        role = request.form.get('role', 'user')
        location = request.form.get('location', '').strip().lower() or None
        
        db = get_db()
        try:
            db.execute("INSERT INTO users (username, role, email, password, location) VALUES (?, ?, ?, ?, ?)", (username, role, email, password, location))
            db.commit()
            flash('Account created successfully! Please login.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Email already exists.', 'error')
            
    return render_template('signup.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('index'))

@app.route('/dashboard/user')
def user_dashboard():
    if not is_logged_in() or session.get('role') != 'user': return redirect(url_for('login'))
        
    db = get_db()
    issues = db.execute('''
        SELECT c.*, 
        (SELECT COUNT(*) FROM votes v WHERE v.issue_id = c.id) as votes_computed,
        CASE 
            WHEN priority >= 5 THEN 'High'
            WHEN priority >= 3 THEN 'Medium'
            ELSE 'Low'
        END as priority_badge,
        (SELECT COUNT(*) FROM feedback f WHERE f.issue_id = c.id) as has_feedback
        FROM issues c ORDER BY c.id DESC
    ''').fetchall()
    
    user_points = db.execute("SELECT points FROM users WHERE id = ?", (session['user_id'],)).fetchone()['points']
    notifications = db.execute("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 5", (session['user_id'],)).fetchall()
    
    return render_template('user_dashboard.html', complaints=issues, points=user_points, notifications=notifications)

@app.route('/report_issue', methods=['POST'])
def report_issue():
    if not is_logged_in() or session.get('role') != 'user': 
        return redirect(url_for('login'))
        
    try:
        title = request.form.get('title', 'Unknown Issue')
        description = request.form.get('description', 'No details provided.')
        category = request.form.get('category', 'Other / General')
        confidence = request.form.get('confidence', 0)
        location = request.form.get('location')
        
        if not location:
            flash("Please ensure you explicitly select a Location Area before proceeding!", "error")
            return redirect(url_for('user_dashboard'))
            
        location = location.strip().lower()
        
        db = get_db()
        
        image_url = 'https://images.unsplash.com/photo-1515162816999-a0c47dc192f7?auto=format&fit=crop&q=80&w=800'
        upload_folder = os.path.join(app.root_path, 'static', 'uploads')
        if not os.path.exists(upload_folder): os.makedirs(upload_folder)
            
        if 'image' in request.files and request.files['image'].filename != '':
            file = request.files['image']
            filename = secure_filename(file.filename)
            file.save(os.path.join(upload_folder, filename))
            image_url = url_for('static', filename='uploads/' + filename)
        
        priority = 3
        
        # Auto Assign Logically
        worker_id = None
        worker = db.execute("SELECT id FROM users WHERE role = 'worker' AND LOWER(TRIM(location)) = LOWER(TRIM(?)) LIMIT 1", (location,)).fetchone()
        
        if worker:
            worker_id = worker['id']
            c_status = 'Assigned'
        else:
            c_status = 'Pending'
        
        cursor = db.cursor()
        cursor.execute(
            "INSERT INTO issues (user_id, title, description, category, location, priority, confidence, image, worker_id, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (session['user_id'], title, description, category, location, priority, confidence, image_url, worker_id, c_status)
        )
        issue_id = cursor.lastrowid
        
        if worker_id:
            cursor.execute("INSERT INTO tasks (issue_id, worker_id) VALUES (?, ?)", (issue_id, worker_id))
            cursor.execute("UPDATE users SET total_tasks = COALESCE(total_tasks, 0) + 1 WHERE id = ?", (worker_id,))
        
        cursor.execute("UPDATE users SET points = COALESCE(points, 0) + 10 WHERE id = ?", (session['user_id'],))
        db.commit()
        
        create_notification(session['user_id'], f"You earned 10 points for reporting: {title}")
    
        flash(f'Issue successfully submitted manually! Category applied: {category}. You earned 10 points!', 'success')
    except Exception as e:
        import traceback
        traceback.print_exc()
        flash(f'Error actively blocking submission: {str(e)}', 'error')
        
    return redirect(url_for('user_dashboard'))

@app.route('/vote/<int:issue_id>', methods=['POST'])
def vote_issue(issue_id):
    if not is_logged_in(): return redirect(url_for('login'))
        
    db = get_db()
    existing_vote = db.execute("SELECT id FROM votes WHERE issue_id = ? AND user_id = ?", (issue_id, session['user_id'])).fetchone()
    if existing_vote:
        flash('You have already voted on this issue.', 'error')
        return redirect(request.referrer)

    issue = db.execute("SELECT user_id, title FROM issues WHERE id = ?", (issue_id,)).fetchone()
    
    db.execute("INSERT INTO votes (issue_id, user_id) VALUES (?, ?)", (issue_id, session['user_id']))
    db.execute("UPDATE issues SET priority = priority + 2 WHERE id = ?", (issue_id,))
    
    if issue and issue['user_id'] != session['user_id']:
        db.execute("UPDATE users SET points = points + 5 WHERE id = ?", (issue['user_id'],))
        create_notification(issue['user_id'], f"Your report '{issue['title']}' received an upvote! (+5 points)")
    
    db.commit()
    flash('Community vote added!', 'success')
    return redirect(request.referrer)

@app.route('/dashboard/admin')
def admin_dashboard():
    if not is_logged_in() or session.get('role') != 'admin': return redirect(url_for('login'))
        
    db = get_db()
    status_filter = request.args.get('status', '%')
    cat_filter = request.args.get('category', '%')
    
    query = """SELECT c.*, u.username as reporter_name FROM issues c 
               JOIN users u ON c.user_id = u.id 
               WHERE c.status LIKE ? AND c.category LIKE ?
               ORDER BY c.priority DESC, c.id DESC"""
               
    issues = db.execute(query, (status_filter, cat_filter)).fetchall()
    workers = db.execute("SELECT * FROM users WHERE role = 'worker'").fetchall()
    workers_stats = []
    for w in workers:
        active = db.execute("SELECT COUNT(*) as cnt FROM tasks WHERE worker_id = ? AND status != 'Completed'", (w['id'],)).fetchone()['cnt']
        workers_stats.append({'id': w['id'], 'username': w['username'], 'location': w['location'], 'rating': w['rating'], 'tasks_completed': w['tasks_completed'], 'active': active})
    
    raw_all = db.execute("SELECT status FROM issues").fetchall()
    total = len(raw_all)
    resolved = sum(1 for c in raw_all if c['status'] == 'Resolved')
    pending = total - resolved
    
    return render_template('admin_dashboard.html', complaints=issues, workers=workers_stats, stats={'total': total, 'resolved': resolved, 'pending': pending})

@app.route('/assign_task', methods=['POST'])
def assign_task():
    if not is_logged_in() or session.get('role') != 'admin': return redirect(url_for('login'))
        
    issue_id = request.form['complaint_id']
    worker_id = request.form['worker_id']
    
    db = get_db()
    db.execute("INSERT INTO tasks (issue_id, worker_id) VALUES (?, ?)", (issue_id, worker_id))
    db.execute("UPDATE issues SET status = 'Assigned', worker_id = ? WHERE id = ?", (worker_id, issue_id))
    db.execute("UPDATE users SET total_tasks = total_tasks + 1 WHERE id = ?", (worker_id,))
    
    reporter = db.execute("SELECT user_id, title FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if reporter: create_notification(reporter['user_id'], f"Your issue '{reporter['title']}' has been Assigned to a worker.")
        
    db.commit()
    flash('Task assigned successfully.', 'success')
    return redirect(url_for('admin_dashboard'))

@app.route('/dashboard/worker')
def worker_dashboard():
    if not is_logged_in() or session.get('role') != 'worker': return redirect(url_for('login'))
        
    db = get_db()
    worker_stats = db.execute("SELECT * FROM users WHERE id = ?", (session['user_id'],)).fetchone()
    tasks = db.execute('''
        SELECT c.* 
        FROM issues c 
        WHERE c.worker_id = ? ORDER BY c.priority DESC
    ''', (session['user_id'],)).fetchall()
    
    available_tasks = []
    if worker_stats and worker_stats['location']:
        available_tasks = db.execute('''
            SELECT * FROM issues 
            WHERE worker_id IS NULL AND LOWER(TRIM(location)) = LOWER(TRIM(?))
            ORDER BY priority DESC
        ''', (worker_stats['location'],)).fetchall()
        
    return render_template('worker_dashboard.html', tasks=tasks, available_tasks=available_tasks, worker=worker_stats)

@app.route('/take_task/<int:issue_id>', methods=['POST'])
def take_task(issue_id):
    if not is_logged_in() or session.get('role') != 'worker': return redirect(url_for('login'))
        
    db = get_db()
    w_id = session['user_id']
    
    active_cnt = db.execute("SELECT COUNT(*) as cnt FROM tasks WHERE worker_id = ? AND status != 'Completed'", (w_id,)).fetchone()['cnt']
    if active_cnt >= 3:
        flash('You can only have up to 3 active tasks at a time!', 'error')
        return redirect(url_for('worker_dashboard'))
        
    db.execute("UPDATE issues SET worker_id = ?, status = 'In Progress' WHERE id = ?", (w_id, issue_id))
    db.execute("INSERT INTO tasks (issue_id, worker_id, status) VALUES (?, ?, 'In Progress')", (issue_id, w_id))
    db.execute("UPDATE users SET total_tasks = COALESCE(total_tasks, 0) + 1 WHERE id = ?", (w_id,))
    
    reporter = db.execute("SELECT user_id, title FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if reporter: create_notification(reporter['user_id'], f"A worker has manually picked up your issue '{reporter['title']}'!")
    
    db.commit()
    flash('You have actively taken up this issue!', 'success')
    return redirect(url_for('worker_dashboard'))

@app.route('/update_worker_status', methods=['POST'])
def update_worker_status():
    if not is_logged_in() or session.get('role') != 'worker': return redirect(url_for('login'))
    
    issue_id = request.form['complaint_id']
    new_status = request.form['status']
    
    db = get_db()
    db.execute("UPDATE tasks SET status = ? WHERE issue_id = ?", (new_status, issue_id))
    db.execute("UPDATE issues SET status = ? WHERE id = ?", (new_status, issue_id))
    
    reporter = db.execute("SELECT user_id, title FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if reporter: create_notification(reporter['user_id'], f"Status update for '{reporter['title']}': {new_status}")
    
    db.commit()
    flash('Task status updated dynamically.', 'success')
    return redirect(url_for('worker_dashboard'))

@app.route('/resolve_task', methods=['POST'])
def resolve_task():
    if not is_logged_in() or session.get('role') != 'worker': return redirect(url_for('login'))
        
    issue_id = request.form['complaint_id']
    proof_url = 'https://images.unsplash.com/photo-1584813539806-2538b8d918c6?auto=format&fit=crop&q=80&w=800'
    w_id = session['user_id']
    
    if 'proof_image' in request.files and request.files['proof_image'].filename != '':
        file = request.files['proof_image']
        filename = secure_filename(file.filename)
        upload_folder = os.path.join(app.root_path, 'static', 'uploads')
        if not os.path.exists(upload_folder): os.makedirs(upload_folder)
        file.save(os.path.join(upload_folder, filename))
        proof_url = url_for('static', filename='uploads/' + filename)

    db = get_db()
    db.execute("UPDATE tasks SET status = 'Completed', completed_at = CURRENT_TIMESTAMP WHERE issue_id = ?", (issue_id,))
    db.execute("UPDATE issues SET status = 'Resolved', completion_image = ?, completion_time = CURRENT_TIMESTAMP WHERE id = ?", (proof_url, issue_id))
    
    db.execute("UPDATE users SET tasks_completed = tasks_completed + 1 WHERE id = ?", (w_id,))
    
    reporter = db.execute("SELECT user_id, title FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if reporter:
        create_notification(reporter['user_id'], f"Your issue '{reporter['title']}' has been resolved")
        
    db.commit()
    flash('Task marked as resolved with proof.', 'success')
    return redirect(url_for('worker_dashboard'))

@app.route('/submit_feedback', methods=['POST'])
def submit_feedback():
    if not is_logged_in() or session.get('role') != 'user': return redirect(url_for('login'))
    
    issue_id = request.form['complaint_id']
    rating = int(request.form['rating'])
    comments = request.form['comments']
    
    db = get_db()
    c_info = db.execute("SELECT worker_id FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if c_info and c_info['worker_id']:
        w_id = c_info['worker_id']
        db.execute("INSERT INTO feedback (issue_id, worker_id, user_rating, comments) VALUES (?, ?, ?, ?)", (issue_id, w_id, rating, comments))
        
        avg_feedback = db.execute("SELECT AVG(user_rating) as avg_r FROM feedback WHERE worker_id = ?", (w_id,)).fetchone()['avg_r']
        if avg_feedback:
            w_stats = db.execute("SELECT tasks_completed, fast_responses, total_tasks FROM users WHERE id = ?", (w_id,)).fetchone()
            base_rating = min((w_stats['tasks_completed'] * 2 + w_stats['fast_responses'] * 3) / max((w_stats['total_tasks'] or 1), 1), 5.0)
            final_rating = (base_rating + float(avg_feedback)) / 2.0
            db.execute("UPDATE users SET rating = ? WHERE id = ?", (round(final_rating, 1), w_id))
        
    db.commit()
    flash('Feedback submitted!', 'success')
    return redirect(url_for('user_dashboard'))

@app.route('/leaderboard')
def leaderboard():
    db = get_db()
    users = db.execute("SELECT username as name, points FROM users WHERE role = 'user' ORDER BY points DESC LIMIT 10").fetchall()
    return render_template('leaderboard.html', users=users)

@app.route('/heatmap')
def heatmap():
    db = get_db()
    raw_points = db.execute("SELECT location, category, priority FROM issues WHERE status != 'Resolved'").fetchall()
    
    import random
    points = []
    for p in raw_points:
        points.append({
            "location": p['location'],
            "category": p['category'],
            "priority": p['priority'],
            "x": random.randint(10, 90),
            "y": random.randint(10, 90)
        })
        
    return render_template('heatmap.html', points=points)

if __name__ == '__main__':
    # Initialize DB with drop=False so data PERMANENTLY SAVES across code updates!
    init_db(drop=False)
    app.run(debug=True)
