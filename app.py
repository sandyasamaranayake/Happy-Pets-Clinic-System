import os
import os
from dotenv import load_dotenv

load_dotenv()
import requests
from datetime import datetime, date
from flask import Flask, render_template, redirect, url_for, request, jsonify, flash
from flask_login import LoginManager, login_required
from models import db, User, Pet
from sqlalchemy import or_
from auth.routes import auth_bp
from ai_assistant import ai_bp

app = Flask(__name__)
app.config['SECRET_KEY'] = 'happy_pets_secret_key_123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///happypets.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# Optional Gemini API Key for Floating AI Care Assistant
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "YOUR_GEMINI_API_KEY")

db.init_app(app)

login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Register Authentication Blueprint (Leader's Module - Untouched)
app.register_blueprint(auth_bp)
app.register_blueprint(ai_bp)

@app.route('/')
def index():
    return redirect(url_for('auth.login'))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', active_page='dashboard')

# ==================== YOUR MODULE: PET RECORDS & REGISTRATION ====================

@app.route('/pet-list')
@login_required
def pet_list():
    return render_template('PetList.html', active_page='pet_list')

@app.route('/register-pet', methods=['GET', 'POST'])
@login_required
def register_pet():
    if request.method == 'POST':
        last_pet = Pet.query.order_by(Pet.id.desc()).first()
        next_num = (last_pet.id + 1) if last_pet else 1
        pet_code = f"PT-{next_num:03d}"

        dob_str = request.form.get('dob')
        age_mos = 1
        if dob_str:
            try:
                birth = datetime.strptime(dob_str, "%Y-%m-%d").date()
                today = date.today()
                age_mos = max(1, (today.year - birth.year) * 12 + (today.month - birth.month))
            except ValueError:
                age_mos = 1

        weight_val = request.form.get('weight')

        new_pet = Pet(
            pet_code=pet_code,
            name=request.form.get('pet_name'),
            species=request.form.get('species'),
            breed=request.form.get('breed'),
            dob=dob_str,
            age_months=age_mos,
            gender=request.form.get('gender', 'Male'),
            weight=float(weight_val) if weight_val else None,
            color_markings=request.form.get('color_markings'),
            owner_name=request.form.get('owner_name'),
            owner_nic=request.form.get('owner_nic', '').strip().upper(),
            owner_phone=request.form.get('phone_number'),
            email=request.form.get('email'),
            emergency_contact=request.form.get('emergency_contact'),
            address=request.form.get('address'),
            preferred_vet=request.form.get('preferred_vet'),
            status='Active'
        )

        db.session.add(new_pet)
        db.session.commit()

        flash(f"Successfully registered {new_pet.name} ({pet_code})!", "success")
        return redirect(url_for('register_pet'))

    return render_template('RegisterNewPet.html', active_page='register_pet')

# ==================== AJAX REST APIs FOR PET LIST ====================

@app.route('/api/pets', methods=['GET'])
@login_required
def get_pets():
    search = request.args.get('search', '').strip().lower()
    pet_type = request.args.get('type', 'All')
    age_filter = request.args.get('age', 'All')
    status = request.args.get('status', 'All')

    query = Pet.query
    if pet_type != 'All':
        query = query.filter_by(species=pet_type)
    if status != 'All':
        query = query.filter_by(status=status)

    pets = query.order_by(Pet.id.asc()).all()
    filtered = []

    for p in pets:
        pet_dict = p.to_dict()
        code = pet_dict['pet_code'].lower()
        age_m = pet_dict['age_months']
        owner_nic = (p.owner_nic or '').lower()

        if search and not (
            search in code or
            search in p.name.lower() or
            search in p.owner_name.lower() or
            search in (p.breed or '').lower() or
            search in owner_nic
        ):
            continue

        if age_filter == '0-12' and not (age_m <= 12):
            continue
        elif age_filter == '13-36' and not (13 <= age_m <= 36):
            continue
        elif age_filter == '37+' and not (age_m >= 37):
            continue

        filtered.append(pet_dict)

    return jsonify(filtered)

@app.route('/api/pets', methods=['POST'])
@login_required
def create_pet():
    data = request.get_json()
    last_pet = Pet.query.order_by(Pet.id.desc()).first()
    next_num = (last_pet.id + 1) if last_pet else 1

    new_pet = Pet(
        pet_code=f"PT-{next_num:03d}",
        name=data['name'],
        species=data['pet_type'],
        breed=data['breed'],
        age_months=int(data['age_months']),
        owner_name=data['owner_name'],
        owner_nic=data.get('owner_nic', '').strip().upper() or None,
        owner_phone=data.get('owner_phone', 'N/A'),
        status=data.get('status', 'Active')
    )
    db.session.add(new_pet)
    db.session.commit()
    return jsonify(new_pet.to_dict()), 201

@app.route('/api/pets/<int:pet_id>', methods=['PUT'])
@login_required
def update_pet(pet_id):
    pet = db.session.get(Pet, pet_id)
    if not pet:
        return jsonify({'error': 'Pet not found'}), 404

    data = request.get_json()
    pet.name = data.get('name', pet.name)
    pet.species = data.get('pet_type', pet.species)
    pet.breed = data.get('breed', pet.breed)
    pet.age_months = int(data.get('age_months', pet.age_months))
    pet.owner_name = data.get('owner_name', pet.owner_name)
    pet.owner_nic = data.get('owner_nic', pet.owner_nic)
    pet.owner_phone = data.get('owner_phone', pet.owner_phone)
    pet.status = data.get('status', pet.status)

    db.session.commit()
    return jsonify(pet.to_dict())

@app.route('/api/pets/<int:pet_id>', methods=['DELETE'])
@login_required
def delete_pet(pet_id):
    pet = db.session.get(Pet, pet_id)
    if not pet:
        return jsonify({'error': 'Pet not found'}), 404

    db.session.delete(pet)
    db.session.commit()
    return jsonify({'message': 'Deleted'})

# ==================== FLOATING AI CARE ASSISTANT API ====================

@app.route('/api/ai-assistant', methods=['POST'])
@login_required
def ai_assistant():
    data = request.get_json()
    user_message = data.get('message', '').strip()
    if not user_message:
        return jsonify({'reply': 'Please enter a question about pet care or symptoms.'}), 400

    if GEMINI_API_KEY == "YOUR_GEMINI_API_KEY":
        pets_count = Pet.query.count()
        return jsonify({
            'reply': f"AI Assistant is active! Currently {pets_count} pets are registered in the system. Add your GEMINI_API_KEY in app.py for live AI advice."
        })

    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={GEMINI_API_KEY}"
    payload = {
        "contents": [{
            "parts": [{
                "text": (
                    "You are the Happy Pets Clinic AI Care Assistant. Provide concise, friendly veterinary care "
                    "and registration guidance for clinic staff and doctors.\n\n"
                    f"User Question: {user_message}"
                )
            }]
        }]
    }
    try:
        res = requests.post(url, json=payload, timeout=15)
        result = res.json()
        return jsonify({'reply': result['candidates'][0]['content']['parts'][0]['text']})
    except Exception:
        return jsonify({'reply': 'AI Assistant is temporarily unavailable.'}), 500

# ==================== SEED SAMPLE PETS ====================

def seed_pets():
    if not Pet.query.first():
        pets = [
            Pet(pet_code='PT-001', name='Tommy', species='Dog', breed='Golden Retriever', age_months=24, gender='Male', owner_name='Kamal', owner_phone='0771234567', status='Active'),
            Pet(pet_code='PT-002', name='Milo', species='Cat', breed='Persian', age_months=12, gender='Male', owner_name='Nimal', owner_phone='0712345678', status='Active'),
            Pet(pet_code='PT-003', name='Bruno', species='Dog', breed='Labrador', age_months=36, gender='Male', owner_name='Amal', owner_phone='0763456789', status='Active'),
            Pet(pet_code='PT-004', name='Luna', species='Cat', breed='Siamese', age_months=8, gender='Female', owner_name='Rashmi', owner_phone='0754567890', status='Active'),
            Pet(pet_code='PT-005', name='Buddy', species='Dog', breed='Beagle', age_months=48, gender='Male', owner_name='Saman', owner_phone='0725678901', status='Inactive'),
        ]
        db.session.add_all(pets)
        db.session.commit()

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)



    from werkzeug.security import generate_password_hash
from models import db, User

with app.app_context():
    db.create_all()
    
    # 1. Doctor Account
    if not User.query.filter_by(email='doctor@clinic.com').first():
        doc = User(
            username='Dr. Udayakantha',
            email='doctor@clinic.com',
            password=generate_password_hash('1234'),
            role='Doctor'
        )
        db.session.add(doc)
        
    # 2. Staff Account
    if not User.query.filter_by(email='staff@clinic.com').first():
        staff = User(
            username='Clinic Staff',
            email='staff@clinic.com',
            password=generate_password_hash('1234'),
            role='Staff'
        )
        db.session.add(staff)

    # 3. Pet Owner Account
    if not User.query.filter_by(email='owner@clinic.com').first():
        owner = User(
            username='Kamal Perera',
            email='owner@clinic.com',
            password=generate_password_hash('1234'),
            role='Pet Owner'
        )
        db.session.add(owner)
        
    db.session.commit()



def seed_users():
    from werkzeug.security import generate_password_hash

    if not User.query.filter_by(email='doctor@clinic.com').first():
        db.session.add(User(
            username='Dr. Udayakantha',
            email='doctor@clinic.com',
            password=generate_password_hash('1234'),
            role='Doctor'
        ))

    if not User.query.filter_by(email='staff@clinic.com').first():
        db.session.add(User(
            username='Clinic Staff',
            email='staff@clinic.com',
            password=generate_password_hash('1234'),
            role='Staff'
        ))

    if not User.query.filter_by(email='owner@clinic.com').first():
        db.session.add(User(
            username='Kamal Perera',
            email='owner@clinic.com',
            password=generate_password_hash('1234'),
            role='Pet Owner'
        ))

    db.session.commit()

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        seed_users()
        seed_pets()
    app.run(debug=True)
from flask import Flask, render_template, redirect, url_for
from flask_login import LoginManager, login_required
from models import db, User
from auth.routes import auth_bp
from ai_assistant import ai_bp  # Dilshan - AI Care Assistant (HP-9, HP-10)
from settings import settings_bp  # Dilshan - Account Settings (HP-11, HP-12)

app = Flask(__name__)
app.config['SECRET_KEY'] = 'happy_pets_secret_key_123'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///happypets.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.init_app(app)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# Register Authentication Blueprint
app.register_blueprint(auth_bp)

# Register AI Care Assistant Blueprint
app.register_blueprint(ai_bp)

# Register Account Settings Blueprint
app.register_blueprint(settings_bp)

@app.route('/')
def index():
    return redirect(url_for('auth.login'))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html')

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)



    from werkzeug.security import generate_password_hash
from models import db, User

with app.app_context():
    db.create_all()
    
    # 1. Doctor Account
    if not User.query.filter_by(email='doctor@clinic.com').first():
        doc = User(
            username='Dr. Udayakantha',
            email='doctor@clinic.com',
            password=generate_password_hash('1234'),
            role='Doctor'
        )
        db.session.add(doc)
        
    # 2. Staff Account
    if not User.query.filter_by(email='staff@clinic.com').first():
        staff = User(
            username='Clinic Staff',
            email='staff@clinic.com',
            password=generate_password_hash('1234'),
            role='Staff'
        )
        db.session.add(staff)

    # 3. Pet Owner Account
    if not User.query.filter_by(email='owner@clinic.com').first():
        owner = User(
            username='Kamal Perera',
            email='owner@clinic.com',
            password=generate_password_hash('1234'),
            role='Pet Owner'
        )
        db.session.add(owner)
        
    db.session.commit()
