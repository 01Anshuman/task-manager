from flask import Flask, request, jsonify, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import date, timedelta
import os

app = Flask(__name__, static_folder='static')
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-change-in-prod')

# Railway provides DATABASE_URL with 'postgres://' but SQLAlchemy requires 'postgresql://'
_db_url = os.environ.get('DATABASE_URL', 'sqlite:///tasks.db')
if _db_url.startswith('postgres://'):
    _db_url = _db_url.replace('postgres://', 'postgresql://', 1)
app.config['SQLALCHEMY_DATABASE_URI'] = _db_url
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = os.environ.get('DATABASE_URL') is not None  # True in prod

db = SQLAlchemy(app)
login_manager = LoginManager(app)

# ── Models ────────────────────────────────────────────────
from flask_login import UserMixin

class User(UserMixin, db.Model):
    id       = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(200), nullable=False)
    tasks    = db.relationship('Task', backref='owner', lazy=True, cascade='all, delete')

class Task(db.Model):
    id         = db.Column(db.Integer, primary_key=True)
    user_id    = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    title      = db.Column(db.String(200), nullable=False)
    priority   = db.Column(db.String(10), default='medium')
    due        = db.Column(db.String(10), nullable=True)
    done       = db.Column(db.Boolean, default=False)
    done_date  = db.Column(db.String(10), nullable=True)
    created    = db.Column(db.String(10), default=lambda: str(date.today()))

@login_manager.user_loader
def load_user(uid):
    return User.query.get(int(uid))

# ── Auth routes ───────────────────────────────────────────
@app.route('/register', methods=['POST'])
def register():
    d = request.get_json()
    if not d or not d.get('username') or not d.get('password'):
        return jsonify({'error': 'username and password required'}), 400
    if User.query.filter_by(username=d['username']).first():
        return jsonify({'error': 'username taken'}), 409
    u = User(username=d['username'], password=generate_password_hash(d['password']))
    db.session.add(u)
    db.session.commit()
    login_user(u)
    return jsonify({'message': 'registered', 'username': u.username}), 201

@app.route('/login', methods=['POST'])
def login():
    d = request.get_json()
    u = User.query.filter_by(username=d.get('username')).first()
    if not u or not check_password_hash(u.password, d.get('password', '')):
        return jsonify({'error': 'invalid credentials'}), 401
    login_user(u)
    return jsonify({'message': 'logged in', 'username': u.username})

@app.route('/logout', methods=['POST'])
@login_required
def logout():
    logout_user()
    return jsonify({'message': 'logged out'})

@app.route('/me')
def me():
    if current_user.is_authenticated:
        return jsonify({'username': current_user.username})
    return jsonify({'username': None})

# ── Task routes ───────────────────────────────────────────
@app.route('/api/tasks', methods=['GET'])
@login_required
def get_tasks():
    tasks = Task.query.filter_by(user_id=current_user.id).all()
    return jsonify([t_to_dict(t) for t in tasks])

@app.route('/api/tasks', methods=['POST'])
@login_required
def add_task():
    d = request.get_json()
    t = Task(
        user_id  = current_user.id,
        title    = d['title'],
        priority = d.get('priority', 'medium'),
        due      = d.get('due') or None
    )
    db.session.add(t)
    db.session.commit()
    return jsonify(t_to_dict(t)), 201

@app.route('/api/tasks/<int:tid>', methods=['PATCH'])
@login_required
def update_task(tid):
    t = Task.query.filter_by(id=tid, user_id=current_user.id).first_or_404()
    d = request.get_json()
    if 'done' in d:
        t.done = d['done']
        t.done_date = str(date.today()) if d['done'] else None
    if 'title' in d:    t.title = d['title']
    if 'priority' in d: t.priority = d['priority']
    if 'due' in d:      t.due = d['due'] or None
    db.session.commit()
    return jsonify(t_to_dict(t))

@app.route('/api/tasks/<int:tid>', methods=['DELETE'])
@login_required
def delete_task(tid):
    t = Task.query.filter_by(id=tid, user_id=current_user.id).first_or_404()
    db.session.delete(t)
    db.session.commit()
    return jsonify({'deleted': tid})

# ── Streak route ──────────────────────────────────────────
@app.route('/api/streak')
@login_required
def get_streak():
    tasks = Task.query.filter_by(user_id=current_user.id, done=True).all()
    done_dates = sorted({t.done_date for t in tasks if t.done_date}, reverse=True)

    streak = 0
    check = date.today()
    for d in done_dates:
        if d == str(check):
            streak += 1
            check -= timedelta(days=1)
        elif d < str(check):
            break

    today_str = str(date.today())
    week_ago  = str(date.today() - timedelta(days=6))
    today_done  = sum(1 for t in tasks if t.done_date == today_str)
    active      = Task.query.filter_by(user_id=current_user.id, done=False).count()
    week_done   = sum(1 for t in tasks if t.done_date and t.done_date >= week_ago)
    total_done  = len(tasks)

    return jsonify({
        'streak': streak,
        'today_done': today_done,
        'today_total': today_done + active,
        'week_done': week_done,
        'total_done': total_done
    })

# ── Serve frontend ────────────────────────────────────────
@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve(path):
    return send_from_directory(app.static_folder, 'index.html')

def t_to_dict(t):
    return {
        'id': t.id, 'title': t.title, 'priority': t.priority,
        'due': t.due, 'done': t.done, 'done_date': t.done_date, 'created': t.created
    }

# Create tables on startup (works for both gunicorn and direct run)
with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True)