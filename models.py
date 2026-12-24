from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import date, datetime, timezone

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
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), index=True)
    age_recorded_on = db.Column(db.Date)
    name = db.Column(db.String(100), nullable=False)
    species = db.Column(db.String(50), nullable=False)
    breed = db.Column(db.String(100))
    age_months = db.Column(db.Integer, nullable=False)
    owner_name = db.Column(db.String(100), nullable=False)
    owner_phone = db.Column(db.String(20), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    owner = db.relationship('User', foreign_keys=[owner_id], backref=db.backref('pets', lazy=True))


class PetPlannerProfile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pet_id = db.Column(db.Integer, db.ForeignKey('pet.id'), unique=True, nullable=False)
    sex = db.Column(db.String(20))
    weight_kg = db.Column(db.Float)
    temperature_c = db.Column(db.Float)
    next_vet_visit = db.Column(db.Date)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    pet = db.relationship('Pet', backref=db.backref('planner_profile', uselist=False))


class VaccinationRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    pet_id = db.Column(db.Integer, db.ForeignKey('pet.id'), nullable=False, index=True)
    vaccine_code = db.Column(db.String(40), nullable=False)
    administered_on = db.Column(db.Date, nullable=False, default=date.today)
    next_due_on = db.Column(db.Date)
    recorded_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    pet = db.relationship('Pet', backref=db.backref('vaccination_records', lazy=True))
    recorded_by = db.relationship('User')

    __table_args__ = (
        db.UniqueConstraint(
            'pet_id',
            'vaccine_code',
            'administered_on',
            name='uq_pet_vaccine_administered_on',
        ),
    )