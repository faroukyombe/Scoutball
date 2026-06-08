from flask import Flask, render_template, request, redirect, session, flash
import os
import sqlite3

app = Flask(__name__)
app.secret_key = 'scoutball-secret-key'

app.config['UPLOAD_FOLDER'] = 'static/videos'
DB_NAME = 'scoutball.db'


# -------- DATABASE HELPERS --------
def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE,
            password TEXT,
            role TEXT,
            email TEXT,
            phone TEXT,
            age INTEGER,
            height INTEGER,
            weight INTEGER,
            preferred_leg TEXT,
            position TEXT,
            country TEXT,
            gender TEXT
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS videos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT,
            filename TEXT
        )
    """)

    conn.commit()
    conn.close()


# -------- CREATE DEFAULT ADMIN --------
def create_admin():
    conn = get_db()
    cur = conn.cursor()
    
    admin = cur.execute("SELECT * FROM users WHERE role='admin'").fetchone()
    if not admin:
        cur.execute("""
            INSERT INTO users (username, password, role, email)
            VALUES (?, ?, ?, ?)
        """, ('admin', 'admin123', 'admin', 'admin@example.com'))
        conn.commit()
        print("✅ Admin account created: username='admin', password='admin123'")
    conn.close()


# -------- HOME --------
@app.route('/')
def index():
    if 'user' in session:
        if session['role'] == 'player':
            return redirect('/player')
        elif session['role'] == 'admin':
            return redirect('/admin')
        return redirect('/feed')
    return render_template('index.html')


# -------- REGISTER --------
@app.route('/register/<role>', methods=['GET', 'POST'])
def register(role):
    if role not in ['player', 'scout']:
        return redirect('/')

    session.clear()

    if request.method == 'POST':
        if request.form.get('password') != request.form.get('confirm_password', request.form['password']):
            flash("Passwords do not match")
            return redirect(request.url)

        try:
            conn = get_db()
            conn.execute("""
                INSERT INTO users (username, password, role, email, phone)
                VALUES (?, ?, ?, ?, ?)
            """, (
                request.form['username'],
                request.form['password'],
                role,
                request.form.get('email', ''),
                request.form.get('phone', '')
            ))
            conn.commit()
            conn.close()

            session['user'] = request.form['username']
            session['role'] = role

            return redirect('/player' if role == 'player' else '/feed')

        except sqlite3.IntegrityError:
            flash("Username already exists")
            return redirect(request.url)

    return render_template('register.html', role=role)


# -------- LOGIN --------
from flask import Flask, render_template, request, redirect, session, flash

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        conn = get_db()
        user = conn.execute(
            "SELECT * FROM users WHERE username=? AND password=?",
            (request.form['username'], request.form['password'])
        ).fetchone()
        conn.close()

        if user:
            session.clear()
            session['user'] = user['username']
            session['role'] = user['role']
            if user['role'] == 'player':
                return redirect('/player')
            elif user['role'] == 'admin':
                return redirect('/admin')
            else:
                return redirect('/feed')

        flash("Invalid username or password")  # <-- inline flash

    return render_template('login.html')


# -------- LOGOUT --------
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')


# -------- PLAYER DASHBOARD --------
@app.route('/player', methods=['GET', 'POST'])
def player():
    if session.get('role') != 'player':
        return redirect('/login')

    conn = get_db()

    # Upload video
    if request.method == 'POST' and 'video' in request.files:
        video = request.files.get('video')
        if video and video.filename:
            os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
            path = os.path.join(app.config['UPLOAD_FOLDER'], video.filename)
            video.save(path)

            conn.execute(
                "INSERT INTO videos (username, filename) VALUES (?, ?)",
                (session['user'], video.filename)
            )
            conn.commit()

    # Delete video
    if request.method == 'POST' and 'delete_video' in request.form:
        filename = request.form['delete_video']
        conn.execute(
            "DELETE FROM videos WHERE username=? AND filename=?",
            (session['user'], filename)
        )
        conn.commit()

        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        if os.path.exists(file_path):
            os.remove(file_path)

    videos = conn.execute(
        "SELECT * FROM videos WHERE username=?",
        (session['user'],)
    ).fetchall()

    conn.close()
    return render_template('player.html', videos=videos)


# -------- PLAYER PROFILE --------
@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if session.get('role') != 'player':
        return redirect('/feed')

    conn = get_db()

    if request.method == 'POST':
        conn.execute("""
            UPDATE users SET
                age=?,
                height=?,
                weight=?,
                preferred_leg=?,
                position=?,
                country=?,
                gender=?
            WHERE username=?
        """, (
            request.form['age'],
            request.form['height'],
            request.form['weight'],
            request.form['preferred_leg'],
            request.form['position'],
            request.form['country'],
            request.form['gender'],
            session['user']
        ))
        conn.commit()

    user = conn.execute(
        "SELECT * FROM users WHERE username=?",
        (session['user'],)
    ).fetchone()

    conn.close()
    return render_template('profile.html', user=user)


# -------- FEED WITH FILTERS --------
@app.route('/feed')
def feed():
    if 'user' not in session:
        return redirect('/login')

    position = request.args.get('position')
    min_age = request.args.get('min_age')
    max_age = request.args.get('max_age')

    query = """
        SELECT
            videos.id AS video_id,
            videos.filename,
            users.username,
            users.email,
            users.age,
            users.height,
            users.weight,
            users.preferred_leg,
            users.position,
            users.country,
            users.gender
        FROM videos
        JOIN users ON videos.username = users.username
        WHERE users.role = 'player'
    """

    params = []

    if position:
        query += " AND users.position = ?"
        params.append(position)

    if min_age:
        query += " AND users.age >= ?"
        params.append(min_age)

    if max_age:
        query += " AND users.age <= ?"
        params.append(max_age)

    conn = get_db()
    players = conn.execute(query, params).fetchall()
    conn.close()

    return render_template(
        'feed.html',
        players=players,
        role=session['role'],
        selected_position=position,
        min_age=min_age,
        max_age=max_age
    )


# -------- ADMIN DASHBOARD --------
@app.route('/admin')
def admin_dashboard():
    if session.get('role') != 'admin':
        return redirect('/login')

    conn = get_db()

    # Stats
    total_players = conn.execute("SELECT COUNT(*) FROM users WHERE role='player'").fetchone()[0]
    total_scouts = conn.execute("SELECT COUNT(*) FROM users WHERE role='scout'").fetchone()[0]
    total_admins = conn.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
    total_videos = conn.execute("SELECT COUNT(*) FROM videos").fetchone()[0]

    # Recent activity
    recent_users = conn.execute("""
        SELECT username, role, id
        FROM users
        ORDER BY id DESC
        LIMIT 5
    """).fetchall()

    recent_videos = conn.execute("""
        SELECT username, filename, id
        FROM videos
        ORDER BY id DESC
        LIMIT 5
    """).fetchall()

    conn.close()

    return render_template(
        'admin.html',
        total_players=total_players,
        total_scouts=total_scouts,
        total_admins=total_admins,
        total_videos=total_videos,
        recent_users=recent_users,
        recent_videos=recent_videos
    )



# -------- ADMIN DELETE USER --------
@app.route('/admin/delete-user/<int:user_id>', methods=['POST'])
def delete_user(user_id):
    if session.get('role') != 'admin':
        return redirect('/login')

    conn = get_db()
    user = conn.execute("SELECT username, role FROM users WHERE id=?", (user_id,)).fetchone()
    
    if user:
        # Prevent deleting admin account
        if user['role'] == 'admin':
            flash("❌ Cannot delete the admin account!")
            conn.close()
            return redirect('/admin')

        # Delete associated videos
        videos = conn.execute("SELECT filename FROM videos WHERE username=?", (user['username'],)).fetchall()
        for v in videos:
            path = os.path.join(app.config['UPLOAD_FOLDER'], v['filename'])
            if os.path.exists(path):
                os.remove(path)

        # Delete user and their videos from DB
        conn.execute("DELETE FROM videos WHERE username=?", (user['username'],))
        conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        conn.commit()
        flash(f"User {user['username']} deleted successfully.")
    else:
        flash("User not found.")

    conn.close()
    return redirect('/admin')



# -------- ADMIN DELETE VIDEO --------
@app.route('/admin/delete-video/<int:video_id>', methods=['POST'])
def admin_delete_video(video_id):
    if session.get('role') != 'admin':
        return redirect('/login')

    conn = get_db()
    video = conn.execute("SELECT filename FROM videos WHERE id=?", (video_id,)).fetchone()
    if video:
        path = os.path.join(app.config['UPLOAD_FOLDER'], video['filename'])
        if os.path.exists(path):
            os.remove(path)
        conn.execute("DELETE FROM videos WHERE id=?", (video_id,))
        conn.commit()
        flash(f"Video {video['filename']} deleted successfully.")
    else:
        flash("Video not found.")
    conn.close()
    return redirect('/admin')


# -------- RUN --------
if __name__ == '__main__':
    init_db()
    create_admin()
    app.run(debug=True, use_reloader=False)
