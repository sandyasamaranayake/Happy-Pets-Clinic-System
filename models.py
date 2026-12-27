from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime, date

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    username = db.Column(db.String(50), unique=True, nullable=False)
    nic = db.Column(db.String(20), unique=True, nullable=True)
    phone = db.Column(db.String(15), nullable=True)
    address = db.Column(db.String(200), nullable=True)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), nullable=False) # Doctor, Pet Owner, Staff

class Pet(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pet_code = db.Column(db.String(20), unique=True, nullable=True)
    name = db.Column(db.String(100), nullable=False)
    species = db.Column(db.String(50), nullable=False)
    breed = db.Column(db.String(100), nullable=False)
    dob = db.Column(db.String(20), nullable=True)
    age_months = db.Column(db.Integer, nullable=False, default=1)
    gender = db.Column(db.String(20), nullable=True, default='Male')
    weight = db.Column(db.Float, nullable=True)
    color_markings = db.Column(db.String(150), nullable=True)
    

    # Owner Details
    owner_name = db.Column(db.String(100), nullable=False)
    owner_nic = db.Column(db.String(20), nullable=True, index=True)
    owner_phone = db.Column(db.String(30), nullable=False)
    email = db.Column(db.String(120), nullable=True)
    emergency_contact = db.Column(db.String(30), nullable=True)
    address = db.Column(db.String(250), nullable=True)
    preferred_vet = db.Column(db.String(100), nullable=True)
    status = db.Column(db.String(20), default='Active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def calculate_age_months(self):
        if self.dob:
            try:
                birth = datetime.strptime(self.dob, "%Y-%m-%d").date()
                today = date.today()
                months = (today.year - birth.year) * 12 + (today.month - birth.month)
                return max(1, months)
            except ValueError:
                pass
        return self.age_months or 1

    def to_dict(self):
        return {
            'id': self.id,
            'pet_code': self.pet_code or f"PT-{self.id:03d}",
            'name': self.name,
            'pet_type': self.species,
            'breed': self.breed or '',
            'dob': self.dob or '',
            'age_months': self.calculate_age_months(),
            'gender': self.gender or 'Male',
            'weight': self.weight or '',
           'owner_name': self.owner_name,
            'owner_nic': self.owner_nic or '',
            'owner_phone': self.owner_phone or '',
            'preferred_vet': self.preferred_vet or '',
            'status': self.status or 'Active'
        }