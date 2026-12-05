from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import datetime

db = SQLAlchemy()

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    username = db.Column(db.String(50), unique=True, nullable=False)
    phone = db.Column(db.String(15), nullable=True)
    address = db.Column(db.String(200), nullable=True)
    password = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), nullable=False) # Doctor, Pet Owner, Staff

class Pet(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pet_code = db.Column(db.String(20), unique=True, nullable=True)
    name = db.Column(db.String(100), nullable=False)
    species = db.Column(db.String(50), nullable=False)
    breed = db.Column(db.String(100))
    age_months = db.Column(db.Integer, nullable=False)
    gender = db.Column(db.String(20), nullable=True, default='Male')
    weight_kg = db.Column(db.Float, nullable=True)
    owner_name = db.Column(db.String(100), nullable=False)
    owner_phone = db.Column(db.String(20), nullable=False)
    owner_email = db.Column(db.String(120), nullable=True)
    owner_address = db.Column(db.String(250), nullable=True)
    medical_notes = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), default='Active')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'pet_code': self.pet_code or f"PT-{self.id:03d}",
            'name': self.name,
            'pet_type': self.species,
            'breed': self.breed or '',
            'age_months': self.age_months,
            'gender': self.gender or 'Male',
            'weight_kg': self.weight_kg or '',
            'owner_name': self.owner_name,
            'owner_phone': self.owner_phone or '',
            'owner_email': self.owner_email or '',
            'owner_address': self.owner_address or '',
            'medical_notes': self.medical_notes or '',
            'status': self.status or 'Active'
        }