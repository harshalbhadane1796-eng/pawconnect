from flask import Flask, render_template, request, redirect, url_for, flash, session
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from models import db
import os
import random

app = Flask(__name__)
app.secret_key = 'super_secret_hackathon_key' # for flash messages
if os.environ.get('FLASK_ENV') == 'production':
    app.config['UPLOAD_FOLDER'] = '/tmp/uploads'
else:
    app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static', 'uploads')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024 # 16 MB max

# Ensure upload directory exists
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

# Initialize database
db.init_db()

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Mock AI Classification Function
def classify_animal_image(image_path):
    # A lightweight mock function to simulate AI computer vision processing for a hackathon
    labels = ['Golden Retriever', 'Persian Cat', 'German Shepherd', 'Siamese Cat', 'Maine Coon', 'Unknown Mix']
    return f"AI Suggests: {random.choice(labels)}"

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session or session.get('role') != 'Admin':
            flash('Admin access required!', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password:
            flash('Username and password are required', 'error')
            return redirect(url_for('register'))
            
        conn = db.get_db_connection()
        user_exists = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        
        if user_exists:
            flash('Username already taken', 'error')
            conn.close()
            return redirect(url_for('register'))
        
        # Make very first user an Admin inherently
        total_users = conn.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        role = 'Admin' if total_users == 0 else 'User'
        
        hashed_pw = generate_password_hash(password)
        conn.execute('INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)', 
                     (username, hashed_pw, role))
        conn.commit()
        conn.close()
        
        flash('Registration successful! Please log in.', 'success')
        return redirect(url_for('login'))
        
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        conn = db.get_db_connection()
        user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        conn.close()
        
        if user and check_password_hash(user['password_hash'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['role'] = user['role']
            flash(f'Logged in successfully as {user["username"]}!', 'success')
            return redirect(url_for('index'))
        else:
            flash('Invalid username or password', 'error')
            
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'success')
    return redirect(url_for('index'))

@app.route('/')
def index():
    conn = db.get_db_connection()
    total_animals = conn.execute('SELECT COUNT(*) FROM animals').fetchone()[0]
    available_animals = conn.execute('SELECT COUNT(*) FROM animals WHERE status = "Available"').fetchone()[0]
    adopted_animals = conn.execute('SELECT COUNT(*) FROM animals WHERE status = "Adopted"').fetchone()[0]
    recent_reports = conn.execute('''
        SELECT * FROM animals 
        ORDER BY CASE WHEN priority="Emergency" THEN 1 ELSE 2 END, id DESC 
        LIMIT 3
    ''').fetchall()
    
    # Calculate most common breed safely
    breed_row = conn.execute('SELECT breed, COUNT(breed) as cnt FROM animals WHERE breed IS NOT NULL AND trim(breed) != "" GROUP BY breed ORDER BY cnt DESC LIMIT 1').fetchone()
    common_breed = breed_row['breed'] if breed_row else "N/A"
    conn.close()
    
    return render_template('index.html', 
                           total=total_animals, 
                           available=available_animals, 
                           adopted=adopted_animals,
                           recent=recent_reports,
                           common_breed=common_breed)

@app.route('/report', methods=['GET'])
def report():
    return render_template('report.html')

@app.route('/submit', methods=['POST'])
def submit_report():
    name = request.form.get('name', '').strip()
    animal_type = request.form.get('type')
    breed = request.form.get('breed', '').strip()
    age = request.form.get('age', '').strip()
    condition = request.form.get('condition')
    location = request.form.get('location', '').strip()
    description = request.form.get('description', '').strip()
    priority = request.form.get('priority', 'Normal')
    
    if not animal_type or not condition or not location:
        flash('Please fill in all required fields securely.', 'error')
        return redirect(url_for('report'))
    
    # Image handling
    if 'image' not in request.files:
        flash('No file part', 'error')
        return redirect(request.url)
    
    file = request.files['image']
    if file.filename == '':
        flash('No selected file', 'error')
        return redirect(request.url)
        
    image_path = ''
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        # Add random prefix to avoid collisions
        unique_filename = f"{random.randint(1000, 9999)}_{filename}"
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], unique_filename)
        file.save(filepath)
        
        # relative path for serving
        image_path = f"uploads/{unique_filename}"
        
        # In a real app we would call AI classification here and maybe save it to DB
        # ai_pred = classify_animal_image(filepath)

    conn = db.get_db_connection()
    conn.execute('''
        INSERT INTO animals (name, type, breed, age, condition, location, description, image_path, status, priority)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Available', ?)
    ''', (name, animal_type, breed, age, condition, location, description, image_path, priority))
    conn.commit()
    conn.close()
    
    if priority == 'Emergency':
        flash('EMERGENCY REPORTED. Thank you for your urgent help!', 'error')
    else:
        flash('Animal reported successfully! Thank you for helping.', 'success')
    return redirect(url_for('adopt'))

@app.route('/adopt')
def adopt():
    conn = db.get_db_connection()
    # Sort emergencies first!
    animals = conn.execute('SELECT * FROM animals ORDER BY CASE WHEN priority="Emergency" THEN 1 ELSE 2 END, id DESC').fetchall()
    conn.close()
    return render_template('adopt.html', animals=animals)

@app.route('/search')
def search():
    query = request.args.get('q', '').lower()
    status_filter = request.args.get('status', '')
    type_filter = request.args.get('animal_type', '')
    
    conn = db.get_db_connection()
    sql = 'SELECT * FROM animals WHERE 1=1'
    params = []
    
    if query:
        sql += ' AND (LOWER(name) LIKE ? OR LOWER(breed) LIKE ? OR LOWER(location) LIKE ?)'
        wildcard_query = f'%{query}%'
        params.extend([wildcard_query, wildcard_query, wildcard_query])
        
    if status_filter:
        sql += ' AND status = ?'
        params.append(status_filter)
        
    if type_filter:
        sql += ' AND type = ?'
        params.append(type_filter)
        
    # Always sort emergencies first in search results too
    sql += ' ORDER BY CASE WHEN priority="Emergency" THEN 1 ELSE 2 END, id DESC'
    
    animals = conn.execute(sql, params).fetchall()
    conn.close()
    
    return render_template('adopt.html', animals=animals, search_query=query, current_status=status_filter, current_type=type_filter)

@app.route('/update_status/<int:animal_id>', methods=['POST'])
def update_status(animal_id):
    new_status = request.form.get('status')
    if new_status in ['Available', 'Adopted']:
        conn = db.get_db_connection()
        conn.execute('UPDATE animals SET status = ? WHERE id = ?', (new_status, animal_id))
        conn.commit()
        conn.close()
        flash('Status updated successfully.', 'success')
    
    referrer = request.referrer
    if referrer and 'admin' in referrer:
        return redirect(url_for('admin'))
    return redirect(url_for('adopt'))

@app.route('/volunteer', methods=['GET', 'POST'])
def volunteer():
    conn = db.get_db_connection()
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        contact = request.form.get('contact', '').strip()
        location = request.form.get('location', '').strip()
        
        if name and contact and location:
            conn.execute('INSERT INTO volunteers (name, contact, location) VALUES (?, ?, ?)', (name, contact, location))
            conn.commit()
            flash('Successfully registered as a volunteer!', 'success')
            return redirect(url_for('volunteer'))
            
    # Fetch active emergencies for volunteers to see
    emergencies = conn.execute('SELECT * FROM animals WHERE priority="Emergency" AND status="Available" ORDER BY id DESC').fetchall()
    conn.close()
    return render_template('volunteer.html', emergencies=emergencies)

@app.route('/community', methods=['GET', 'POST'])
def community():
    conn = db.get_db_connection()
    
    if request.method == 'POST':
        username = request.form.get('username')
        content = request.form.get('content')
        if username and content:
            conn.execute('INSERT INTO posts (username, content) VALUES (?, ?)', (username, content))
            conn.commit()
            flash('Post added successfully!', 'success')
            return redirect(url_for('community'))
            
    # Fetch posts
    posts_raw = conn.execute('SELECT * FROM posts ORDER BY timestamp DESC').fetchall()
    
    # Fetch all comments and group by post_id
    comments_raw = conn.execute('SELECT * FROM comments ORDER BY timestamp ASC').fetchall()
    conn.close()
    
    # Bundle posts with their comments
    posts = []
    for p in posts_raw:
        post_dict = dict(p)
        post_dict['comments'] = [c for c in comments_raw if c['post_id'] == p['id']]
        posts.append(post_dict)
        
    return render_template('community.html', posts=posts)

@app.route('/like_post/<int:post_id>', methods=['POST'])
def like_post(post_id):
    conn = db.get_db_connection()
    conn.execute('UPDATE posts SET likes = likes + 1 WHERE id = ?', (post_id,))
    conn.commit()
    conn.close()
    return redirect(url_for('community'))

@app.route('/comment_post/<int:post_id>', methods=['POST'])
def comment_post(post_id):
    username = request.form.get('username', 'Anonymous').strip()
    if not username:
        username = 'Anonymous'
    content = request.form.get('content', '').strip()
    
    if content:
        conn = db.get_db_connection()
        conn.execute('INSERT INTO comments (post_id, username, content) VALUES (?, ?, ?)', (post_id, username, content))
        conn.commit()
        conn.close()
        flash('Comment added!', 'success')
    else:
        flash('Comment cannot be empty.', 'error')
        
    return redirect(url_for('community'))

@app.route('/vets')
def vets():
    return render_template('vets.html')

@app.route('/admin')
@admin_required
def admin():
    conn = db.get_db_connection()
    animals = conn.execute('SELECT * FROM animals ORDER BY id DESC').fetchall()
    conn.close()
    return render_template('admin.html', animals=animals)

@app.route('/admin/delete/<int:animal_id>', methods=['POST'])
@admin_required
def delete_animal(animal_id):
    conn = db.get_db_connection()
    conn.execute('DELETE FROM animals WHERE id = ?', (animal_id,))
    conn.commit()
    conn.close()
    flash('Entry deleted successfully.', 'success')
    return redirect(url_for('admin'))

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=3000, debug=True)
