from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from datetime import date, datetime, timedelta, timezone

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
    breed = db.Column(db.String(100))
    dob = db.Column(db.String(20), nullable=True)
    age_months = db.Column(db.Integer, nullable=False, default=1)
    age_recorded_on = db.Column(db.Date)
    gender = db.Column(db.String(20), nullable=True)
    weight = db.Column(db.Float, nullable=True)
    color_markings = db.Column(db.String(150), nullable=True)

    # Owner Details
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), index=True)
    owner_name = db.Column(db.String(100), nullable=False)
    owner_nic = db.Column(db.String(20), nullable=True, index=True)
    owner_phone = db.Column(db.String(30), nullable=False)
    email = db.Column(db.String(120), nullable=True)
    emergency_contact = db.Column(db.String(30), nullable=True)
    address = db.Column(db.String(250), nullable=True)
    preferred_vet = db.Column(db.String(100), nullable=True)
    status = db.Column(db.String(20), default='Active')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    owner = db.relationship('User', foreign_keys=[owner_id], backref=db.backref('pets', lazy=True))

    @property
    def birth_date(self):
        """The date of birth, or None when it is not known."""
        try:
            return date.fromisoformat(self.dob) if self.dob else None
        except ValueError:
            return None

    @property
    def estimated_birth_date(self):
        return self.birth_date or self._age_recorded_date() - timedelta(days=self.age_months * 30)

    def _age_recorded_date(self):
        return self.age_recorded_on or (self.created_at.date() if self.created_at else date.today())

    def calculate_age_months(self):
        """Age today, from the date of birth or from the recorded age."""
        start, today = self.birth_date or self._age_recorded_date(), date.today()
        months = (today.year - start.year) * 12 + today.month - start.month
        if today.day < start.day:
            months -= 1
        return max(months, 0) + (0 if self.birth_date else self.age_months)

    def to_dict(self):
        return {
            'id': self.id,
            'pet_code': self.pet_code or f"PT-{self.id:03d}",
            'name': self.name,
            'pet_type': self.species,
            'breed': self.breed or '',
            'dob': self.dob or '',
            'age_months': self.calculate_age_months(),
            'gender': self.gender or '',
            'weight': self.weight or '',
            'owner_id': self.owner_id,
            'owner_name': self.owner_name,
            'owner_nic': self.owner_nic or '',
            'owner_phone': self.owner_phone or '',
            'preferred_vet': self.preferred_vet or '',
            'status': self.status or 'Active'
        }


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


class HealthRecord(db.Model):
    """One clinic visit with the doctor's note."""
    id = db.Column(db.Integer, primary_key=True)
    pet_id = db.Column(db.Integer, db.ForeignKey('pet.id'), nullable=False, index=True)
    visited_on = db.Column(db.Date, nullable=False, default=date.today)
    reason = db.Column(db.String(200), nullable=False)
    diagnosis = db.Column(db.Text)
    treatment = db.Column(db.Text)
    doctor_note = db.Column(db.Text)
    recorded_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'))
    created_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    pet = db.relationship('Pet', backref=db.backref('health_records', lazy=True))
    recorded_by = db.relationship('User')
