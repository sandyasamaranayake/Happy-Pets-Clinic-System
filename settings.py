# Dilshan - Account Settings (HP-11, HP-12)
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from models import db

settings_bp = Blueprint("settings", __name__)


@settings_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings_page():
    if request.method == "POST":
        action = request.form.get("action")

        # 1. Update profile details
        if action == "profile":
            name = request.form.get("name", "").strip()
            if not name:
                flash("Name cannot be empty.", "danger")
            else:
                if hasattr(current_user, "name"):
                    current_user.name = name
                elif hasattr(current_user, "username"):
                    current_user.username = name

                if hasattr(current_user, "phone"):
                    current_user.phone = request.form.get("phone", "").strip()
                if hasattr(current_user, "address"):
                    current_user.address = request.form.get("address", "").strip()

                db.session.commit()
                flash("Profile updated successfully.", "success")

        # 2. Change password
        elif action == "password":
            current_pw = request.form.get("current_password", "")
            new_pw = request.form.get("new_password", "")
            confirm_pw = request.form.get("confirm_password", "")

            if not check_password_hash(current_user.password, current_pw):
                flash("Current password is wrong.", "danger")
            elif len(new_pw) < 6:
                flash("New password must be at least 6 characters.", "danger")
            elif new_pw != confirm_pw:
                flash("New passwords do not match.", "danger")
            else:
                current_user.password = generate_password_hash(new_pw)
                db.session.commit()
                flash("Password changed successfully.", "success")

        else:
            flash("Invalid settings action.", "warning")

        # Redirect so refreshing the page does not submit the form again
        return redirect(url_for("settings.settings_page"))

    return render_template("settings.html")