import hmac
import math
import os
import secrets
from datetime import date, timedelta

import click
import requests
from dotenv import load_dotenv
from flask import (
    Flask, abort, flash, jsonify, make_response, redirect, render_template, request, session, url_for,
)
from flask_login import LoginManager, current_user, login_required
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename
from models import db, HealthRecord, Pet, PetPlannerProfile, User, VaccinationRecord
from ai_assistant import ai_bp
from auth.routes import auth_bp
from planner_report import build_health_report, build_planner_report
from settings import settings_bp

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'happy_pets_secret_key_123')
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
    return db.session.get(User, int(user_id))

app.register_blueprint(auth_bp)
app.register_blueprint(ai_bp)
app.register_blueprint(settings_bp)

CLINIC_ROLES = {'doctor', 'staff', 'admin'}
PET_SPECIES = [
    'Dog', 'Cat', 'Rabbit', 'Ferret', 'Bird', 'Monkey', 'Cow', 'Goat',
    'Sheep', 'Pig', 'Horse', 'Donkey', 'Chicken', 'Duck', 'Poultry', 'Other',
]

# Initial due dates are calculated from the pet's registered age and are
# reminders for staff review, not a substitute for veterinarian instructions.
VACCINE_SCHEDULES = {
    'dog': [
        ('dhpp_1', 'DHPP (1st Dose)', 42, '6-8 weeks', None, ''),
        ('dhpp_2', 'DHPP (2nd Dose)', 70, '10-12 weeks', None, ''),
        ('dhpp_3', 'DHPP Booster', 112, '14-16 weeks', None, 'Final puppy dose is at 16 weeks or later.'),
        ('dhpp_juvenile', 'DHPP Booster (6-12 months)', 183, '6-12 months', None, ''),
        ('rabies_1', 'Rabies (1st Dose)', 84, '12-16 weeks', None, 'Follow local law and vaccine label.'),
        ('dhpp_adult', 'DHPP Booster (adult)', 365, '6-12 months, then every 3 years', 1095, 'Confirm the adult interval with a veterinarian.'),
        ('rabies_adult', 'Rabies Booster', 365, '1 year, then every 1-3 years', 365, 'Default reminder is 1 year; confirm local law and vaccine label.'),
    ],
    'cat': [
        ('fvrcp_1', 'FVRCP (1st Dose)', 42, '6-8 weeks', None, ''),
        ('fvrcp_2', 'FVRCP (2nd Dose)', 70, '10-12 weeks', None, ''),
        ('fvrcp_3', 'FVRCP Booster', 112, '14-16 weeks', None, 'Final kitten dose is at 16 weeks or later.'),
        ('fvrcp_juvenile', 'FVRCP Booster (6-12 months)', 183, '6-12 months', None, ''),
        ('rabies_1', 'Rabies (1st Dose)', 84, '12-16 weeks', None, 'Follow local law and vaccine label.'),
        ('fvrcp_adult', 'FVRCP Booster (adult)', 365, '6-12 months, then every 3 years', 1095, 'Confirm the adult interval with a veterinarian.'),
        ('rabies_adult', 'Rabies Booster', 365, '1 year, then every 1-3 years', 365, 'Default reminder is 1 year; confirm local law and vaccine label.'),
    ],
    'rabbit': [
        ('rhdv2_1', 'RHDV2 (1st Dose)', 35, '5-10 weeks; product-dependent', None, 'Veterinarian must confirm product and timing.'),
        ('rhdv2_booster', 'RHDV2 - annual booster', 365, 'Yearly', 365, 'Confirm product instructions with a veterinarian.'),
        ('myxomatosis_1', 'Myxomatosis (1st Dose)', 42, 'From about 6 weeks, where available', None, 'Only where the vaccine is available and advised.'),
        ('myxomatosis_booster', 'Myxomatosis - booster', 183, 'Every 6-12 months', 183, 'Confirm interval and availability with a veterinarian.'),
    ],
    'ferret': [
        ('distemper_1', 'Canine distemper (1st Dose)', 42, '6-8 weeks', None, 'Ferret vaccine product and local guidance apply.'),
        ('distemper_2', 'Canine distemper - booster 2', 63, 'Every 2-4 weeks until about 14 weeks', None, ''),
        ('distemper_3', 'Canine distemper - booster 3', 84, 'Every 2-4 weeks until about 14 weeks', None, ''),
        ('distemper_4', 'Canine distemper - final series dose', 98, 'Until about 14 weeks', None, ''),
        ('rabies_1', 'Rabies (1st Dose)', 84, '12 weeks', None, 'Follow local law and vaccine label.'),
        ('distemper_adult', 'Canine distemper - annual booster', 365, 'Yearly', 365, 'Confirm the interval with a veterinarian.'),
        ('rabies_adult', 'Rabies - annual booster', 365, 'Yearly', 365, 'Follow local law and vaccine label.'),
    ],
    'goat': [
        ('cdt_1', 'CD&T (1st Dose)', 28, '4-8 weeks', None, ''),
        ('cdt_2', 'CD&T - booster', 56, '4 weeks after first dose', None, ''),
        ('cdt_adult', 'CD&T - annual booster', 365, 'Yearly; time around pregnancy as advised', 365, 'Veterinarian to confirm timing.'),
        ('ppr', 'PPR - veterinarian-directed', None, 'As needed by region', None, 'Regional veterinary guidance required.'),
        ('fmd', 'FMD - veterinarian-directed', None, 'As needed by region', None, 'Regional veterinary guidance required.'),
    ],
    'sheep': [
        ('cdt_1', 'CD&T (1st Dose)', 28, '4-8 weeks', None, ''),
        ('cdt_2', 'CD&T - booster', 56, '4 weeks after first dose', None, ''),
        ('cdt_adult', 'CD&T - annual booster', 365, 'Yearly; time around pregnancy as advised', 365, 'Veterinarian to confirm timing.'),
        ('ppr', 'PPR - veterinarian-directed', None, 'As needed by region', None, 'Regional veterinary guidance required.'),
        ('fmd', 'FMD - veterinarian-directed', None, 'As needed by region', None, 'Regional veterinary guidance required.'),
    ],
    'cow': [
        ('clostridial_1', 'Clostridial (1st Dose)', 60, '2-4 months', None, ''),
        ('clostridial_2', 'Clostridial (2nd Dose)', 88, '4 weeks after first dose', None, ''),
        ('fmd', 'FMD - first dose / booster', 90, '3-6 months, then every 6 months where advised', 180, 'Regional veterinary program required.'),
        ('brucellosis', 'Brucellosis - female calves only', 120, '4-8 months, where used', None, 'Only for eligible animals under local veterinary rules.'),
        ('hs', 'Hemorrhagic septicemia (HS)', 365, 'Yearly, timing per local veterinary advice', 365, ''),
    ],
    'pig': [
        ('erysipelas_1', 'Erysipelas (1st Dose)', 14, '2-4 weeks', None, ''),
        ('erysipelas_2', 'Erysipelas - booster', 28, 'As directed for product', None, ''),
        ('classical_swine_fever', 'Classical swine fever', 42, '6-8 weeks, where permitted', None, 'Only where permitted by local authorities.'),
        ('fmd', 'FMD', 42, '6-8 weeks in endemic areas', None, 'Regional veterinary program required.'),
    ],
    'horse': [
        ('tetanus_1', 'Tetanus (1st Dose)', 120, '4-6 months', None, ''),
        ('influenza_1', 'Influenza (1st Dose)', 120, '4-6 months', None, ''),
        ('tetanus_adult', 'Tetanus - booster', 365, 'Yearly', 365, 'Confirm ongoing interval with veterinarian.'),
        ('influenza_adult', 'Influenza - booster', 365, 'Yearly', 365, 'Confirm ongoing interval with veterinarian.'),
    ],
    'donkey': [
        ('tetanus_1', 'Tetanus (1st Dose)', 120, '4-6 months', None, ''),
        ('influenza_1', 'Influenza (1st Dose)', 120, '4-6 months', None, ''),
        ('tetanus_adult', 'Tetanus - booster', 365, 'Yearly', 365, 'Confirm ongoing interval with veterinarian.'),
        ('influenza_adult', 'Influenza - booster', 365, 'Yearly', 365, 'Confirm ongoing interval with veterinarian.'),
    ],
    'chicken': [
        ('marek', 'Marek disease', 0, 'Day 1', None, 'Typically administered at hatchery.'),
        ('newcastle', 'Newcastle disease', 7, '1-2 weeks', None, 'Local flock program applies.'),
        ('infectious_bronchitis', 'Infectious bronchitis', 7, '1-2 weeks', None, 'Local flock program applies.'),
        ('gumboro', 'Gumboro (IBD)', 14, '2-3 weeks', None, 'Local flock program applies.'),
        ('fowl_pox', 'Fowl pox', 42, '6-8 weeks', None, 'Local flock program applies.'),
        ('fowl_cholera', 'Fowl cholera', 56, '8-12 weeks', None, 'Local flock program applies.'),
    ],
    'duck': [
        ('newcastle', 'Newcastle disease', 7, '1-2 weeks', None, 'Species and local flock program apply.'),
        ('infectious_bronchitis', 'Infectious bronchitis', 7, '1-2 weeks', None, 'Species and local flock program apply.'),
        ('gumboro', 'Gumboro (IBD)', 14, '2-3 weeks', None, 'Species and local flock program apply.'),
        ('fowl_pox', 'Fowl pox', 42, '6-8 weeks', None, 'Species and local flock program apply.'),
        ('fowl_cholera', 'Fowl cholera', 56, '8-12 weeks', None, 'Species and local flock program apply.'),
    ],
    'poultry': [
        ('marek', 'Marek disease', 0, 'Day 1 for chicks', None, 'Only for susceptible poultry and where indicated.'),
        ('newcastle', 'Newcastle disease', 7, '1-2 weeks', None, 'Species and local flock program apply.'),
        ('infectious_bronchitis', 'Infectious bronchitis', 7, '1-2 weeks', None, 'Species and local flock program apply.'),
        ('gumboro', 'Gumboro (IBD)', 14, '2-3 weeks', None, 'Species and local flock program apply.'),
        ('fowl_pox', 'Fowl pox', 42, '6-8 weeks', None, 'Species and local flock program apply.'),
        ('fowl_cholera', 'Fowl cholera', 56, '8-12 weeks', None, 'Species and local flock program apply.'),
    ],
}

VACCINE_NAMES = {rule[0]: rule[1] for rules in VACCINE_SCHEDULES.values() for rule in rules}


def require_clinic_role():
    if current_user.role.lower() not in CLINIC_ROLES:
        abort(403)


def meal_plan_for_pet(pet):
    age_months = pet.calculate_age_months()
    species = pet.species.strip().lower()
    portion_guide = 'Follow the food label for age and weight; confirm portions with your vet.'
    food_species = (
        'dog' if species in {'dog', 'dogs', 'canine'}
        else 'cat' if species in {'cat', 'cats', 'feline'}
        else 'pet'
    )
    growth_food = f"High Protein {'Puppy' if food_species == 'dog' else 'Kitten'} Food"
    if species in {'dog', 'dogs', 'canine', 'cat', 'cats', 'feline'} and age_months <= 3:
        life_stage = 'Puppy / Kitten'
        stage_index = 0
        daily_meals = '3 Meals / Day'
        food_type = growth_food
        portion_guide = 'Small portions based on body weight'
    elif species in {'dog', 'dogs', 'canine', 'cat', 'cats', 'feline'} and age_months < 12:
        life_stage = 'Growing Stage'
        stage_index = 1
        daily_meals = '3 Meals / Day'
        food_type = growth_food
        portion_guide = 'Small portions based on body weight'
    elif species in {'dog', 'dogs', 'canine', 'cat', 'cats', 'feline'}:
        life_stage = 'Adult Stage'
        stage_index = 2
        daily_meals = '2 Meals / Day'
        food_type = f'Age-appropriate adult {food_species} food'
        portion_guide = 'Portions based on body weight'
    elif age_months <= 3:
        life_stage = 'Young animal'
        stage_index = 0
        daily_meals = 'Follow species-specific feeding guidance'
        food_type = f'{food_species.title()}-appropriate feed'
    elif age_months < 12:
        life_stage = 'Growing animal'
        stage_index = 1
        daily_meals = 'Follow species-specific feeding guidance'
        food_type = f'{food_species.title()}-appropriate feed'
    else:
        life_stage = 'Adult animal'
        stage_index = 2
        daily_meals = 'Follow species-specific feeding guidance'
        food_type = f'{food_species.title()}-appropriate feed'
    stage_descriptions = (
        ['Puppy / Kitten', 'Growing Stage', 'Adult Stage']
        if species in {'dog', 'dogs', 'canine', 'cat', 'cats', 'feline'}
        else ['Young animal', 'Growing animal', 'Adult animal']
    )

    return {
        'age_months': age_months,
        'life_stage': life_stage,
        'stage_index': stage_index,
        'stage_descriptions': stage_descriptions,
        'daily_meals': daily_meals,
        'food_type': food_type,
        'portion_guide': portion_guide,
        'water': 'Fresh water should be available all the time',
    }


def vaccine_schedule_for_pet(pet):
    species_key = pet.species.strip().lower()
    rules = VACCINE_SCHEDULES.get(species_key, [])
    if not rules:
        note = {
            'bird': 'Most pet birds do not need routine vaccines. Polyomavirus or pigeon vaccines require an avian veterinarian.',
            'monkey': 'No monkey-specific vaccines are available. Any off-label plan requires a specialist and legal review.',
            'other': 'No automatic schedule is configured for this animal. Ask its veterinarian to set a plan.',
        }.get(species_key, 'No automatic schedule is configured for this animal. Ask its veterinarian to set a plan.')
        return [], note

    estimated_birth_date = pet.estimated_birth_date
    if species_key == 'cow' and pet.planner_profile and pet.planner_profile.sex == 'Male':
        rules = [rule for rule in rules if rule[0] != 'brucellosis']

    records = (
        VaccinationRecord.query
        .filter_by(pet_id=pet.id)
        .order_by(VaccinationRecord.administered_on.desc(), VaccinationRecord.id.desc())
        .all()
    )
    latest_records = {}
    for record in records:
        latest_records.setdefault(record.vaccine_code, record)

    schedule = []
    for code, name, due_age_days, due_age_label, repeat_days, note in rules:
        record = latest_records.get(code)
        scheduled_on = None
        if record:
            if record.next_due_on:
                scheduled_on = record.next_due_on
            elif repeat_days:
                scheduled_on = record.administered_on + timedelta(days=repeat_days)
        elif due_age_days is not None:
            scheduled_on = estimated_birth_date + timedelta(days=due_age_days)

        if record:
            status, status_class = 'Completed', 'status-complete'
        elif scheduled_on is None:
            status, status_class = 'Vet review', 'status-review'
        elif scheduled_on <= date.today():
            status, status_class = 'Due', 'status-due'
        else:
            status, status_class = 'Upcoming', 'status-upcoming'
        if scheduled_on is None:
            next_status = None
        elif scheduled_on <= date.today():
            next_status = 'Due'
        else:
            next_status = 'Upcoming'

        schedule.append({
            'code': code,
            'name': name,
            'due_age': due_age_label,
            'scheduled_on': scheduled_on,
            'status': status,
            'status_class': status_class,
            'next_status': next_status,
            'record': record,
            'repeat_days': repeat_days,
            'note': note,
        })

    return schedule, None


@app.route('/')
def index():
    return redirect(url_for('auth.login'))

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html', active_page='dashboard')


def get_planner_csrf_token():
    csrf_token = session.get('planner_csrf_token')
    if not csrf_token:
        csrf_token = secrets.token_urlsafe(32)
        session['planner_csrf_token'] = csrf_token
    return csrf_token


def migrate_database_schema():
    inspector = inspect(db.engine)
    if 'user' in inspector.get_table_names():
        if 'nic' not in {column['name'] for column in inspector.get_columns('user')}:
            db.session.execute(text('ALTER TABLE user ADD COLUMN nic VARCHAR(20)'))
            db.session.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS ix_user_nic ON user(nic)'))
            db.session.commit()
    if 'pet' not in inspector.get_table_names():
        return
    pet_columns = {column['name'] for column in inspector.get_columns('pet')}
    if 'owner_id' not in pet_columns:
        db.session.execute(text(
            'ALTER TABLE pet ADD COLUMN owner_id INTEGER REFERENCES user(id)'
        ))
        db.session.execute(text(
            """
            CREATE INDEX IF NOT EXISTS ix_pet_owner_id ON pet(owner_id)
            """
        ))
    pet_columns = {column['name'] for column in inspect(db.engine).get_columns('pet')}
    if 'age_recorded_on' not in pet_columns:
        db.session.execute(text('ALTER TABLE pet ADD COLUMN age_recorded_on DATE'))
        db.session.execute(text(
            """
            UPDATE pet
            SET age_recorded_on = date(created_at)
            WHERE age_recorded_on IS NULL
            """
        ))
        if 'owner_nic' in pet_columns:
            # Pets registered with only an owner NIC get that owner's account.
            db.session.execute(text(
                """
                UPDATE pet
                SET owner_id = (
                    SELECT user.id
                    FROM user
                    WHERE lower(user.role) = 'pet owner'
                      AND upper(trim(user.nic)) = upper(trim(pet.owner_nic))
                    ORDER BY user.id
                    LIMIT 1
                )
                WHERE owner_id IS NULL AND trim(coalesce(owner_nic, '')) != ''
                """
            ))
        db.session.execute(text(
            """
            UPDATE pet
            SET owner_id = (
                SELECT user.id
                FROM user
                WHERE lower(user.role) = 'pet owner'
                  AND lower(trim(user.name)) = lower(trim(pet.owner_name))
                  AND trim(coalesce(user.phone, '')) = trim(pet.owner_phone)
                ORDER BY user.id
                LIMIT 1
            )
            WHERE owner_id IS NULL
            """
        ))

    db.session.commit()

    # Columns added with the Pet List and Register New Pet pages.
    pet_columns = {column['name'] for column in inspect(db.engine).get_columns('pet')}
    for column in Pet.__table__.columns:
        if column.name not in pet_columns:
            column_type = column.type.compile(db.engine.dialect)
            db.session.execute(text(f'ALTER TABLE pet ADD COLUMN {column.name} {column_type}'))
    db.session.execute(text("UPDATE pet SET status = 'Active' WHERE status IS NULL"))
    db.session.execute(text("UPDATE pet SET pet_code = printf('PT-%03d', id) WHERE pet_code IS NULL"))
    db.session.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS ix_pet_pet_code ON pet(pet_code)'))

    db.session.commit()

    record_columns = {column['name'] for column in inspect(db.engine).get_columns('vaccination_record')}
    if 'next_due_on' not in record_columns:
        db.session.execute(text(
            'ALTER TABLE vaccination_record ADD COLUMN next_due_on DATE'
        ))
    db.session.commit()


@app.cli.command('init-db')
def init_db_command():
    """Create missing tables and safely add planner columns to an existing database."""
    with app.app_context():
        db.create_all()
        migrate_database_schema()
    print('Database tables and planner schema are ready.')


@app.cli.command('create-clinic-user')
@click.option('--role', type=click.Choice(['Admin', 'Doctor', 'Staff'], case_sensitive=False), required=True)
@click.option('--username', prompt=True)
@click.option('--name', prompt=True)
def create_clinic_user_command(role, username, name):
    """Create a clinic account; public sign-up is restricted to Pet Owners."""
    with app.app_context():
        if User.query.filter_by(username=username).first():
            raise click.ClickException('That username is already registered.')
        password = click.prompt('Password', hide_input=True, confirmation_prompt=True)
        if len(password) < 8:
            raise click.ClickException('Password must contain at least 8 characters.')
        user = User(
            name=name.strip(),
            username=username.strip(),
            password=generate_password_hash(password),
            role=role.title(),
        )
        db.session.add(user)
        db.session.commit()
        click.echo(f'{user.role} account created with user ID {user.id}.')


# ==================== PET RECORDS & REGISTRATION ====================

def pet_owners():
    return User.query.filter(db.func.lower(User.role) == 'pet owner').order_by(User.name, User.id).all()


def find_pet_owner(owner_id):
    """The Pet Owner account with this ID, or None."""
    if not str(owner_id).isdecimal():
        return None
    owner = db.session.get(User, int(owner_id))
    return owner if owner and owner.role.lower() == 'pet owner' else None


def next_pet_code():
    last_pet = Pet.query.order_by(Pet.id.desc()).first()
    return f"PT-{(last_pet.id + 1) if last_pet else 1:03d}"


def parse_age(value):
    """A whole number of months from 0 to 600, or None."""
    value = str(value).strip()
    return int(value) if value.isdecimal() and int(value) <= 600 else None


@app.route('/pet-list')
@login_required
def pet_list():
    require_clinic_role()
    return render_template(
        'PetList.html', active_page='pet_list', owners=pet_owners(), species_options=PET_SPECIES,
    )


@app.route('/register-pet', methods=['GET', 'POST'])
@login_required
def register_pet():
    require_clinic_role()

    if request.method == 'POST':
        validate_planner_csrf()
        form = {key: value.strip() for key, value in request.form.items()}
        errors = []

        for field, label in (('pet_name', 'pet name'), ('breed', 'breed'),
                             ('owner_name', 'owner name'), ('owner_nic', 'owner NIC'),
                             ('phone_number', 'phone number')):
            if not form.get(field):
                errors.append(f'Enter the {label}.')
        if form.get('species') not in PET_SPECIES:
            errors.append('Choose a supported animal species.')
        owner = find_pet_owner(form.get('owner_id', ''))
        if owner is None:
            errors.append('Choose the Pet Owner account (Owner ID).')

        # The vaccine schedule and meal plan depend on the age, so it is required.
        birth_date, age_months = None, None
        if form.get('dob'):
            try:
                birth_date = date.fromisoformat(form['dob'])
            except ValueError:
                pass
            if birth_date is None or birth_date > date.today():
                errors.append('Enter a valid date of birth that is not in the future.')
        else:
            age_months = parse_age(form.get('age_months', ''))
            if age_months is None:
                errors.append('Enter the date of birth, or the age in months (0-600).')

        weight = None
        if form.get('weight'):
            try:
                weight = float(form['weight'])
            except ValueError:
                pass
            if weight is None or not math.isfinite(weight) or weight <= 0:
                errors.append('Weight must be a number greater than zero.')

        if errors:
            for error in errors:
                flash(error, 'danger')
            return render_template(
                'RegisterNewPet.html', active_page='register_pet', owners=pet_owners(),
                species_options=PET_SPECIES, csrf_token=get_planner_csrf_token(),
                values={key: value for key, value in form.items() if key != 'csrf_token'},
            ), 400

        new_pet = Pet(
            pet_code=next_pet_code(),
            name=form['pet_name'],
            species=form['species'],
            breed=form['breed'],
            dob=birth_date.isoformat() if birth_date else None,
            age_months=age_months or 0,
            age_recorded_on=date.today(),
            gender=form.get('gender') or None,
            weight=weight,
            color_markings=form.get('color_markings'),
            owner_id=owner.id,
            owner_name=form['owner_name'],
            owner_nic=form['owner_nic'].upper(),
            owner_phone=form['phone_number'],
            email=form.get('email'),
            emergency_contact=form.get('emergency_contact'),
            address=form.get('address'),
            preferred_vet=form.get('preferred_vet'),
            status='Active',
        )
        new_pet.age_months = new_pet.calculate_age_months()
        # The planner shows sex and weight from its own profile.
        new_pet.planner_profile = PetPlannerProfile(sex=new_pet.gender, weight_kg=weight)
        db.session.add(new_pet)
        db.session.commit()

        flash(f"Successfully registered {new_pet.name} ({new_pet.pet_code}) for Owner ID #{owner.id}!", "success")
        return redirect(url_for('register_pet'))

    chosen_owner = find_pet_owner(request.args.get('owner_id', ''))
    return render_template(
        'RegisterNewPet.html', active_page='register_pet', owners=pet_owners(),
        species_options=PET_SPECIES, csrf_token=get_planner_csrf_token(),
        values={'owner_id': str(chosen_owner.id)} if chosen_owner else {},
    )


# ==================== AJAX REST APIs FOR PET LIST ====================

@app.route('/api/pets', methods=['GET'])
@login_required
def get_pets():
    require_clinic_role()
    search = request.args.get('search', '').strip().lower()
    pet_type = request.args.get('type', 'All')
    age_filter = request.args.get('age', 'All')
    status = request.args.get('status', 'All')

    query = Pet.query
    if search.startswith('#') and search[1:].isdecimal():
        # "#1" lists only the pets of Owner ID 1.
        query, search = query.filter_by(owner_id=int(search[1:])), ''
    if pet_type != 'All':
        query = query.filter_by(species=pet_type)
    if status != 'All':
        query = query.filter_by(status=status)

    filtered = []
    for pet in query.order_by(Pet.id.asc()).all():
        pet_dict = pet.to_dict()
        age_m = pet_dict['age_months']

        if search and not (
            search == str(pet.owner_id) or
            search in pet_dict['pet_code'].lower() or
            search in pet.name.lower() or
            search in pet.owner_name.lower() or
            search in (pet.breed or '').lower() or
            search in (pet.owner_nic or '').lower()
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


@app.route('/api/pets/<int:pet_id>', methods=['PUT'])
@login_required
def update_pet(pet_id):
    require_clinic_role()
    pet = db.session.get(Pet, pet_id)
    if not pet:
        return jsonify({'error': 'Pet not found'}), 404

    data = request.get_json()
    text = {}
    for key, current in (('name', pet.name), ('breed', pet.breed),
                         ('owner_name', pet.owner_name), ('owner_nic', pet.owner_nic),
                         ('owner_phone', pet.owner_phone)):
        text[key] = str(data.get(key, current) or '').strip()
    if not text['name'] or not text['owner_name']:
        return jsonify({'error': 'Enter the pet name and owner name.'}), 400
    species = data.get('pet_type', pet.species)
    if species not in PET_SPECIES:
        return jsonify({'error': 'Choose a supported animal species.'}), 400
    status = data.get('status', pet.status)
    if status not in ('Active', 'Inactive'):
        return jsonify({'error': 'Choose Active or Inactive.'}), 400
    owner = pet.owner
    if data.get('owner_id'):
        owner = find_pet_owner(data['owner_id'])
        if owner is None:
            return jsonify({'error': 'Choose a valid Pet Owner ID.'}), 400
    age_months = parse_age(data.get('age_months', pet.calculate_age_months()))
    if age_months is None:
        return jsonify({'error': 'Age must be between 0 and 600 months.'}), 400

    pet.name, pet.breed = text['name'], text['breed']
    pet.owner_name, pet.owner_phone = text['owner_name'], text['owner_phone']
    pet.owner_nic = text['owner_nic'].upper() or None
    pet.species, pet.status, pet.owner = species, status, owner
    # A date of birth always decides the age. Re-recording an unchanged age
    # would shift the vaccine dates.
    if pet.birth_date is None and age_months != pet.calculate_age_months():
        pet.age_months = age_months
        pet.age_recorded_on = date.today()

    db.session.commit()
    return jsonify(pet.to_dict())


@app.route('/api/pets/<int:pet_id>', methods=['DELETE'])
@login_required
def delete_pet(pet_id):
    require_clinic_role()
    pet = db.session.get(Pet, pet_id)
    if not pet:
        return jsonify({'error': 'Pet not found'}), 404
    if pet.vaccination_records or pet.health_records:
        return jsonify({
            'error': f'{pet.name} has vaccination or health records, so it cannot be deleted. Set its status to Inactive instead.',
        }), 409

    if pet.planner_profile:
        db.session.delete(pet.planner_profile)
    db.session.delete(pet)
    db.session.commit()
    return jsonify({'message': 'Deleted'})


# ==================== VACCINE & MEAL PLANNER ====================

def search_pet_owners(query=''):
    owner_query = User.query.filter(
        db.func.lower(User.role) == 'pet owner'
    )
    if query:
        nic_matches = db.func.upper(User.nic) == query.upper()
        if query.isdecimal() and len(query) <= 18:
            # New NIC numbers are digits only, like an Owner ID.
            owner_query = owner_query.filter(db.or_(User.id == int(query), nic_matches))
        else:
            owner_query = owner_query.filter(db.or_(
                nic_matches,
                User.name.icontains(query, autoescape=True),
                User.username.icontains(query, autoescape=True),
            ))
    return owner_query.order_by(User.name, User.id).all()


def select_owner_and_pet():
    """Read the owner search and chosen pet from the address.

    Returns the values that the planner, health records and reports pages share.
    Pet owners only ever get their own pets.
    """
    if current_user.role.lower() not in CLINIC_ROLES | {'pet owner'}:
        abort(403)
    requested_pet_id = request.args.get('pet_id')
    if requested_pet_id and not requested_pet_id.isdecimal():
        abort(400, description='Invalid pet selection.')

    owner_query = request.args.get('owner_query', '').strip()
    owner_id_value = request.args.get('owner_id', '').strip()
    owner_id = None
    owner_search_error = None
    owners = []
    if current_user.role.lower() == 'pet owner':
        owner_id = current_user.id
        owner_id_value = str(current_user.id)
    elif owner_id_value:
        if not owner_id_value.isdecimal():
            abort(400, description='Invalid Owner ID.')
        owner_id = int(owner_id_value)
        owner = User.query.filter_by(id=owner_id).first()
        if owner is None or owner.role.lower() != 'pet owner':
            owner_id = -1
            owner_search_error = 'No Pet Owner account was found with that Owner ID.'
        else:
            owners = [owner]
            if owner_query:
                owners = search_pet_owners(owner_query)
                if owner not in owners:
                    owners.append(owner)
    elif owner_query:
        owners = search_pet_owners(owner_query)
        if not owners:
            owner_search_error = 'No Pet Owner account matched that ID, NIC, name or username.'
        elif len(owners) == 1:
            owner = owners[0]
            owner_id = owner.id
            owner_id_value = str(owner.id)
    elif requested_pet_id:
        requested_pet = Pet.query.filter_by(id=int(requested_pet_id)).first()
        if requested_pet is None:
            abort(404)
        owner_id = requested_pet.owner_id
        owner_id_value = str(owner_id or '')
        if owner_id:
            owner = db.session.get(User, owner_id)
            owners = [owner] if owner and owner.role.lower() == 'pet owner' else []
    elif current_user.role.lower() in CLINIC_ROLES:
        owners = search_pet_owners()

    pets = (
        get_planner_pets_query(owner_id=owner_id).order_by(Pet.name).all()
        if owner_id is not None
        else []
    )
    selected_pet = None
    if pets:
        if requested_pet_id:
            selected_pet = next(
                (pet for pet in pets if pet.id == int(requested_pet_id)),
                None,
            )
            if selected_pet is None:
                abort(404)
        else:
            selected_pet = pets[0]

    profile = selected_pet.planner_profile if selected_pet else None
    next_visit_text = 'Not recorded'
    if profile and profile.next_vet_visit:
        days_until_visit = (profile.next_vet_visit - date.today()).days
        visit_date = profile.next_vet_visit.strftime('%b %d')
        if days_until_visit > 0:
            next_visit_text = f'{visit_date} (in {days_until_visit} days)'
        elif days_until_visit == 0:
            next_visit_text = f'{visit_date} (today)'
        else:
            next_visit_text = f'{visit_date} ({abs(days_until_visit)} days ago)'

    is_owner = current_user.role.lower() == 'pet owner'
    return {
        'pets': pets,
        'owners': owners,
        'owner_query': owner_query,
        'owner_id_value': owner_id_value,
        'owner_search_error': owner_search_error,
        'pet': selected_pet,
        'profile': profile,
        'next_visit_text': next_visit_text,
        'can_edit_planner': not is_owner,
        'current_owner_id': current_user.id if is_owner else None,
        'csrf_token': get_planner_csrf_token(),
        'today': date.today().isoformat(),
    }


@app.route('/planner')
@login_required
def planner():
    shared = select_owner_and_pet()
    selected_pet = shared['pet']
    vaccine_schedule, schedule_note = (
        vaccine_schedule_for_pet(selected_pet) if selected_pet else ([], None)
    )
    upcoming_vaccines = [
        item for item in vaccine_schedule
        if item['scheduled_on'] and (not item['record'] or item['repeat_days'])
    ]
    upcoming_vaccines.sort(key=lambda item: item['scheduled_on'])
    next_vaccine = upcoming_vaccines[0] if upcoming_vaccines else None
    reminders = [
        item for item in upcoming_vaccines
        if item['scheduled_on'] <= date.today() + timedelta(days=7)
    ]

    meal_plan = meal_plan_for_pet(selected_pet) if selected_pet else None

    return render_template(
        'vaccine_planner.html',
        **shared,
        vaccine_schedule=vaccine_schedule,
        schedule_note=schedule_note,
        next_vaccine=next_vaccine,
        reminders=reminders,
        meal_plan=meal_plan,
        min_next_due=(date.today() + timedelta(days=1)).isoformat(),
    )


def get_planner_pet_or_404(pet_id):
    pet_query = get_planner_pets_query().filter_by(id=pet_id)
    pet = pet_query.first()
    if pet is None:
        abort(404)
    return pet


def get_planner_pets_query(owner_id=None):
    pet_query = Pet.query
    if current_user.role.lower() == 'pet owner':
        owner_id = current_user.id
    if owner_id is not None:
        pet_query = pet_query.filter_by(owner_id=owner_id)
    return pet_query


def validate_planner_csrf():
    expected_token = session.get('planner_csrf_token', '')
    submitted_token = request.form.get('csrf_token', '')
    if not expected_token or not hmac.compare_digest(expected_token, submitted_token):
        abort(400, description='Invalid planner form token.')


@app.route('/planner/pets/<int:pet_id>/report.pdf')
@login_required
def download_planner_report(pet_id):
    if current_user.role.lower() not in CLINIC_ROLES | {'pet owner'}:
        abort(403)
    pet = get_planner_pet_or_404(pet_id)
    schedule, schedule_note = vaccine_schedule_for_pet(pet)
    meal_plan = meal_plan_for_pet(pet)
    return pdf_download(build_planner_report(
        pet, meal_plan['age_months'], schedule, schedule_note, vaccinations_given(pet), VACCINE_NAMES, meal_plan,
    ), f'vaccine-meal-report-{pet.name}-{pet.id}.pdf')


def vaccinations_given(pet):
    return (
        VaccinationRecord.query
        .filter_by(pet_id=pet.id)
        .order_by(VaccinationRecord.administered_on.desc(), VaccinationRecord.id.desc())
        .all()
    )


def pdf_download(pdf_bytes, file_name):
    response = make_response(pdf_bytes)
    file_name = secure_filename(file_name)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f'attachment; filename="{file_name}"'
    response.headers['Cache-Control'] = 'private, no-store'
    return response


@app.route('/planner/pets/<int:pet_id>/profile', methods=['POST'])
@login_required
def update_planner_profile(pet_id):
    require_clinic_role()
    validate_planner_csrf()
    pet = get_planner_pet_or_404(pet_id)
    sex = request.form.get('sex', '').strip()
    if sex not in {'', 'Male', 'Female', 'Unknown'}:
        abort(400, description='Invalid sex value.')

    profile = PetPlannerProfile.query.filter_by(pet_id=pet.id).first()
    if profile is None:
        profile = PetPlannerProfile(pet_id=pet.id)
        db.session.add(profile)

    profile.sex = sex or None
    for field, column in (
        ('weight_kg', 'weight_kg'),
        ('temperature_c', 'temperature_c'),
    ):
        raw_value = request.form.get(field, '').strip()
        if not raw_value:
            setattr(profile, column, None)
            continue
        try:
            value = float(raw_value)
        except ValueError:
            flash('Weight and temperature must be valid numbers.', 'danger')
            return redirect(url_for('planner', pet_id=pet.id))
        if not math.isfinite(value) or value <= 0:
            flash('Weight and temperature must be greater than zero.', 'danger')
            return redirect(url_for('planner', pet_id=pet.id))
        setattr(profile, column, value)

    raw_visit = request.form.get('next_vet_visit', '').strip()
    if raw_visit:
        try:
            profile.next_vet_visit = date.fromisoformat(raw_visit)
        except ValueError:
            flash('Enter a valid next visit date.', 'danger')
            return redirect(url_for('planner', pet_id=pet.id))
    else:
        profile.next_vet_visit = None

    # Keep the pet record in step with the planner profile.
    pet.gender, pet.weight = profile.sex, profile.weight_kg
    db.session.commit()
    flash('Pet planner profile saved.', 'success')
    return redirect(url_for('planner', pet_id=pet.id))


@app.route('/planner/pets/<int:pet_id>/vaccinations', methods=['POST'])
@login_required
def record_vaccination(pet_id):
    require_clinic_role()
    validate_planner_csrf()
    pet = get_planner_pet_or_404(pet_id)
    vaccine_code = request.form.get('vaccine_code', '')
    allowed_codes = {
        rule[0] for rule in VACCINE_SCHEDULES.get(pet.species.strip().lower(), [])
    }
    if vaccine_code not in allowed_codes:
        abort(400, description='Invalid vaccine schedule item for this animal.')

    raw_date = request.form.get('administered_on', '')
    try:
        administered_on = date.fromisoformat(raw_date)
    except ValueError:
        flash('Enter a valid vaccination date.', 'danger')
        return redirect(url_for('planner', pet_id=pet.id))
    if administered_on > date.today():
        flash('Vaccination date cannot be in the future.', 'danger')
        return redirect(url_for('planner', pet_id=pet.id))

    raw_next_due = request.form.get('next_due_on', '').strip()
    try:
        next_due_on = date.fromisoformat(raw_next_due) if raw_next_due else None
    except ValueError:
        flash('Enter a valid next vaccine date.', 'danger')
        return redirect(url_for('planner', pet_id=pet.id))
    if next_due_on and next_due_on <= administered_on:
        flash('The next vaccine date must be after the administered date.', 'danger')
        return redirect(url_for('planner', pet_id=pet.id))

    duplicate = VaccinationRecord.query.filter_by(
        pet_id=pet.id,
        vaccine_code=vaccine_code,
        administered_on=administered_on,
    ).first()
    if duplicate is None:
        db.session.add(VaccinationRecord(
            pet_id=pet.id,
            vaccine_code=vaccine_code,
            administered_on=administered_on,
            next_due_on=next_due_on,
            recorded_by_user_id=current_user.id,
        ))
        db.session.commit()
        flash('Vaccination record saved.', 'success')
    else:
        flash('That vaccination is already recorded for this date.', 'info')

    return redirect(url_for('planner', pet_id=pet.id))


# ==================== HEALTH RECORDS & REPORTS ====================

HEALTH_NOTE_FIELDS = [
    ('diagnosis', 'Diagnosis'), ('treatment', 'Treatment / medicine'), ('doctor_note', "Doctor's note"),
]


def health_details(pet):
    """The registration details shown on the health record page and PDF."""
    owner, profile = pet.owner, pet.planner_profile
    weight = profile.weight_kg if profile else pet.weight
    return [
        ('Pet', pet.name), ('Pet code', pet.pet_code),
        ('Type', pet.species), ('Breed', pet.breed),
        ('Age', f'{pet.calculate_age_months()} months'), ('Date of birth', pet.dob),
        ('Gender', (profile.sex if profile else None) or pet.gender), ('Weight', f'{weight:.1f} kg' if weight else None),
        ('Color / markings', pet.color_markings), ('Preferred vet', pet.preferred_vet),
        ('Owner', owner.name if owner else pet.owner_name), ('Owner ID', f'#{pet.owner_id}' if pet.owner_id else None),
        ('Phone', (owner.phone if owner else None) or pet.owner_phone), ('Emergency contact', pet.emergency_contact),
        ('Email', pet.email), ('Address', (owner.address if owner else None) or pet.address),
    ]


def health_visits(pet):
    return (
        HealthRecord.query
        .filter_by(pet_id=pet.id)
        .order_by(HealthRecord.visited_on.desc(), HealthRecord.id.desc())
        .all()
    )


@app.route('/health-records')
@login_required
def health_records():
    shared = select_owner_and_pet()
    pet = shared['pet']
    return render_template(
        'health_records.html',
        **shared,
        pet_details=health_details(pet) if pet else [],
        visits=health_visits(pet) if pet else [],
        note_fields=HEALTH_NOTE_FIELDS,
        vaccinations=vaccinations_given(pet) if pet else [],
        vaccine_names=VACCINE_NAMES,
    )


@app.route('/health-records/pets/<int:pet_id>', methods=['POST'])
@login_required
def save_health_record(pet_id):
    """Add a visit, or change the visit named by record_id."""
    require_clinic_role()
    validate_planner_csrf()
    pet = get_planner_pet_or_404(pet_id)
    page = redirect(url_for('health_records', pet_id=pet.id))

    record = HealthRecord(pet_id=pet.id, recorded_by_user_id=current_user.id)
    if request.form.get('record_id'):
        record = HealthRecord.query.filter_by(id=request.form.get('record_id', type=int), pet_id=pet.id).first()
        if record is None:
            abort(404)

    try:
        visited_on = date.fromisoformat(request.form.get('visited_on', ''))
    except ValueError:
        visited_on = None
    reason = request.form.get('reason', '').strip()
    notes = {field: request.form.get(field, '').strip() for field, _ in HEALTH_NOTE_FIELDS}
    if visited_on is None or visited_on > date.today():
        flash('Enter a valid visit date that is not in the future.', 'danger')
        return page
    if not reason or len(reason) > 200:
        flash('Enter the reason for the visit (up to 200 characters).', 'danger')
        return page
    # Browsers send each new line as two characters.
    notes = {field: value.replace('\r\n', '\n') for field, value in notes.items()}
    if any(len(value) > 2000 for value in notes.values()):
        flash('Each note can have up to 2000 characters.', 'danger')
        return page

    record.visited_on, record.reason = visited_on, reason
    for field, value in notes.items():
        setattr(record, field, value or None)
    db.session.add(record)
    db.session.commit()
    flash('Health record saved.', 'success')
    return page


@app.route('/health-records/pets/<int:pet_id>/report.pdf')
@login_required
def download_health_report(pet_id):
    if current_user.role.lower() not in CLINIC_ROLES | {'pet owner'}:
        abort(403)
    pet = get_planner_pet_or_404(pet_id)
    return pdf_download(build_health_report(
        health_details(pet), health_visits(pet), HEALTH_NOTE_FIELDS, vaccinations_given(pet), VACCINE_NAMES,
    ), f'health-record-{pet.name}-{pet.id}.pdf')


@app.route('/reports')
@login_required
def reports():
    return render_template('reports.html', **select_owner_and_pet())


# ==================== FLOATING AI CARE ASSISTANT API ====================

@app.route('/api/ai-assistant', methods=['POST'])
@login_required
def ai_assistant():
    data = request.get_json() or {}
    user_message = data.get('message', '').strip()
    if not user_message:
        return jsonify({'reply': 'Please enter a question about pet care or symptoms.'}), 400

    if GEMINI_API_KEY == "YOUR_GEMINI_API_KEY":
        pets_count = Pet.query.count()
        return jsonify({
            'reply': f"AI Assistant is active! Currently {pets_count} pets are registered in the system. Add your GEMINI_API_KEY in .env for live AI advice."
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

# ==================== SEED SAMPLE USERS AND PETS ====================

def seed_users():
    defaults = [
        ('Dr. Udayakantha', 'doctor', 'Doctor'),
        ('Clinic Staff', 'staff', 'Staff'),
        ('Kamal Perera', 'owner', 'Pet Owner'),
    ]
    for name, username, role in defaults:
        if not User.query.filter_by(username=username).first():
            db.session.add(User(
                name=name,
                username=username,
                password=generate_password_hash('1234'),
                role=role
            ))
    db.session.commit()


def seed_pets():
    # Tommy belongs to the demo owner, so the planner has a pet to show.
    demo_owner = User.query.filter_by(username='owner', role='Pet Owner').first()
    if Pet.query.first():
        # Databases made by an earlier version have the demo pet without an owner.
        demo_pet = Pet.query.filter_by(
            pet_code='PT-001', name='Tommy', owner_name='Kamal', owner_phone='0771234567', owner_id=None,
        ).first()
        if demo_pet and demo_owner:
            demo_pet.owner = demo_owner
            db.session.commit()
    else:
        pets = [
            Pet(pet_code='PT-001', name='Tommy', species='Dog', breed='Golden Retriever', age_months=24, gender='Male', owner=demo_owner, owner_name='Kamal', owner_phone='0771234567', status='Active'),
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
        migrate_database_schema()
        seed_users()
        seed_pets()
    app.run(debug=True)
