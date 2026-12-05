from flask import Flask, render_template, redirect, url_for, request, jsonify
from flask_login import LoginManager, login_required
from models import db, User, Pet
from auth.routes import auth_bp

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

@app.route('/')
def index():
    return redirect(url_for('auth.login'))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', active_page='dashboard')

# ==================== PET RECORDS ROUTES (YOUR MODULE) ====================

@app.route('/pet-list')
@login_required
def pet_list():
    return render_template('PetList.html', active_page='pet_list')

@app.route('/register-pet')
@login_required
def register_pet():
    return render_template('RegisterNewPet.html', active_page='register_pet')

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
        code = (p.pet_code or f"PT-{p.id:03d}").lower()
        if search and not (
            search in code or
            search in p.name.lower() or
            search in p.owner_name.lower() or
            search in (p.breed or '').lower()
        ):
            continue

        if age_filter == '0-12' and not (p.age_months <= 12):
            continue
        elif age_filter == '13-36' and not (13 <= p.age_months <= 36):
            continue
        elif age_filter == '37+' and not (p.age_months >= 37):
            continue

        filtered.append(p.to_dict())

    return jsonify(filtered)

@app.route('/api/pets', methods=['POST'])
@login_required
def create_pet():
    data = request.get_json()
    last_pet = Pet.query.order_by(Pet.id.desc()).first()
    next_num = (last_pet.id + 1) if last_pet else 1

    weight_val = data.get('weight_kg')
    weight_float = float(weight_val) if weight_val not in (None, '') else None

    new_pet = Pet(
        pet_code=f"PT-{next_num:03d}",
        name=data['name'],
        species=data['pet_type'],
        breed=data.get('breed', ''),
        age_months=int(data['age_months']),
        gender=data.get('gender', 'Male'),
        weight_kg=weight_float,
        owner_name=data['owner_name'],
        owner_phone=data.get('owner_phone', 'N/A'),
        owner_email=data.get('owner_email', ''),
        owner_address=data.get('owner_address', ''),
        medical_notes=data.get('medical_notes', ''),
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

# ==================== SEED SAMPLE PETS ====================

def seed_pets():
    if not Pet.query.first():
        pets = [
            Pet(pet_code='PT-001', name='Tommy', species='Dog', breed='Golden Retriever', age_months=24, gender='Male', weight_kg=28.5, owner_name='Kamal', owner_phone='0771234567', status='Active'),
            Pet(pet_code='PT-002', name='Milo', species='Cat', breed='Persian', age_months=12, gender='Male', weight_kg=4.2, owner_name='Nimal', owner_phone='0712345678', status='Active'),
            Pet(pet_code='PT-003', name='Bruno', species='Dog', breed='Labrador', age_months=36, gender='Male', weight_kg=31.0, owner_name='Amal', owner_phone='0763456789', status='Active'),
            Pet(pet_code='PT-004', name='Luna', species='Cat', breed='Siamese', age_months=8, gender='Female', weight_kg=3.5, owner_name='Rashmi', owner_phone='0754567890', status='Active'),
            Pet(pet_code='PT-005', name='Buddy', species='Dog', breed='Beagle', age_months=48, gender='Male', weight_kg=12.0, owner_name='Saman', owner_phone='0725678901', status='Inactive'),
        ]
        db.session.add_all(pets)
        db.session.commit()

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        seed_pets()
    app.run(debug=True)