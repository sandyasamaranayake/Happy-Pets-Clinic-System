# Run: .venv\Scripts\python.exe test_settings.py
# Tests the /settings routes (HP-12) on a throwaway in-memory database.
from flask import Flask
from flask_login import LoginManager
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, User
from settings import settings_bp

app = Flask(__name__)
app.config.update(SECRET_KEY="test", SQLALCHEMY_DATABASE_URI="sqlite:///:memory:", TESTING=True)
db.init_app(app)
lm = LoginManager(app)
lm.user_loader(lambda uid: db.session.get(User, int(uid)))
app.register_blueprint(settings_bp)
app.add_url_rule("/dashboard", "dashboard", lambda: "")

with app.app_context():
    db.create_all()
    db.session.add(User(name="Old", username="u1", password=generate_password_hash("oldpass"), role="Doctor"))
    db.session.commit()

    c = app.test_client()
    with c.session_transaction() as s:
        s["_user_id"] = "1"

    def user():
        db.session.expire_all()
        return db.session.get(User, 1)

    # Profile update
    c.post("/settings", data={"action": "profile", "name": "New Name", "phone": "0771", "address": "Colombo"})
    assert (user().name, user().phone, user().address) == ("New Name", "0771", "Colombo")

    # Empty name is rejected
    c.post("/settings", data={"action": "profile", "name": "  "})
    assert user().name == "New Name"

    # Wrong current password is rejected
    c.post("/settings", data={"action": "password", "current_password": "bad",
                              "new_password": "newpass1", "confirm_password": "newpass1"})
    assert check_password_hash(user().password, "oldpass")

    # Mismatched new passwords are rejected
    c.post("/settings", data={"action": "password", "current_password": "oldpass",
                              "new_password": "newpass1", "confirm_password": "other111"})
    assert check_password_hash(user().password, "oldpass")

    # Valid change works
    c.post("/settings", data={"action": "password", "current_password": "oldpass",
                              "new_password": "newpass1", "confirm_password": "newpass1"})
    assert check_password_hash(user().password, "newpass1")

# Page needs login (outside the app context, so no cached user)
assert app.test_client().get("/settings").status_code == 401

print("All settings tests passed")
