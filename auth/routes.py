# ==============================================================================
# Module: User Authentication & Security
# Developer: R.M.S.M. Samaranayake (Leader)
# JIRA Tasks: SCRUM-6 (Login UI), SCRUM-7 (Password Reset)
# ==============================================================================

import os
import smtplib
from email.message import EmailMessage
import random
from flask import Blueprint, current_app, render_template, redirect, url_for, request, flash
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, User

# Blueprint setup for authentication module
auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

# Mock store for OTP codes
otp_store = {}


def send_reset_otp_email(to_email, username, otp_code):
    sender_email = os.environ.get("MAIL_USERNAME")
    app_password = os.environ.get("MAIL_PASSWORD")

    if not sender_email or not app_password:
        raise ValueError("MAIL_USERNAME හෝ MAIL_PASSWORD environment variables set කර නැහැ.")

    msg = EmailMessage()
    msg["Subject"] = "Password Reset OTP - Happy Pets Clinic"
    msg["From"] = sender_email
    msg["To"] = to_email
    msg.set_content(
        f"Hello {username},\n\n"
        f"Your OTP code to reset your password is: {otp_code}\n\n"
        f"If you did not request this, please ignore this email.\n\n"
        f"Happy Pets Clinic"
    )

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender_email, app_password)
        smtp.send_message(msg)


def page_after_login():
    """The page the user asked for before signing in, or the dashboard.

    Only pages of this site are accepted, so a crafted link cannot send the
    user to another website after login.
    """
    target = request.values.get('next', '')
    if target.startswith('/') and not target.startswith('//') and '\\' not in target and target.isprintable():
        try:
            endpoint, _ = current_app.create_url_adapter(request).match(
                target.split('?', 1)[0], method='GET',
            )
        except HTTPException:
            endpoint = None
        if endpoint and not endpoint.startswith('auth.'):
            return target
    return url_for('dashboard')


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('email', '').strip()  # Form field name or email
        password = request.form.get('password', '').strip()
        selected_role = request.form.get('role', '').strip()

        # Search user by username
        user = User.query.filter_by(username=username).first()

        if user and check_password_hash(user.password, password):
            if selected_role and user.role and user.role.lower() != selected_role.lower():
                flash(f'Role mismatch! Registered as {user.role}', 'danger')
                return render_template('auth/login.html')

            login_user(user)
            flash('Successfully logged in!', 'success')
            return redirect(page_after_login())
        else:
            flash('Invalid username or password.', 'danger')

    return render_template('auth/login.html')

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form.get('name')
        username = request.form.get('username')
        nic = (request.form.get('nic') or '').strip().upper() or None
        phone = request.form.get('phone')
        address = request.form.get('address')
        password = request.form.get('password')

        # Check existing username
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            flash('Username already taken. Please choose another.', 'warning')
            return redirect(url_for('auth.register'))

        if nic and User.query.filter_by(nic=nic).first():
            flash('An account with this NIC already exists. Please login.', 'warning')
            return redirect(url_for('auth.register'))

        # Create new user
        hashed_pw = generate_password_hash(password)
        new_user = User(
            name=name,
            username=username,
            nic=nic,
            phone=phone,
            address=address,
            password=hashed_pw,
            role='Pet Owner'
        )

        db.session.add(new_user)
        db.session.commit()

        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('auth.login'))

    return render_template('auth/register.html')


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth.logged_out'))


@auth_bp.route('/logged-out')
def logged_out():
    if current_user.is_authenticated:
        return redirect(url_for('dashboard'))
    return render_template('auth/logout.html')


@auth_bp.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form.get('email')
        action = request.form.get('action')

        if action == 'send_link':
            flash(f'Password reset link has been sent to {email}', 'success')
            return redirect(url_for('auth.forgot_password'))
        elif action == 'send_otp':
            otp = random.randint(100000, 999999)
            otp_store[email] = otp

            user = User.query.filter_by(username=email).first()
            username = user.username if user else email

            try:
                send_reset_otp_email(email, username, otp)
                flash(f'OTP sent to {email}. Please check your email inbox.', 'success')
            except Exception as e:
                print(f"Email sending error: {e}")
                flash('Failed to send OTP email. Please try again.', 'danger')

            return redirect(url_for('auth.verify_otp', email=email))

    return render_template('auth/forgot_password.html')
            

@auth_bp.route('/verify-otp', methods=['GET', 'POST'])
def verify_otp():
    email = request.args.get('email')
    
    if request.method == 'POST':
        user_otp = request.form.get('otp')
        stored_otp = otp_store.get(email)

        if stored_otp and str(stored_otp) == user_otp:
           
            user = User.query.filter_by(username=email).first()
            if user:
                user.password = generate_password_hash('1234')
                db.session.commit()

            otp_store.pop(email, None)
            flash('OTP verified successfully! Password reset to 1234. Please login.', 'success')
            return redirect(url_for('auth.login'))
        else:
            flash('Invalid OTP code. Please try again.', 'danger')

    return render_template('auth/verify_otp.html', email=email)


@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    email = request.args.get('email')
    if request.method == 'POST':
        new_password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')

        if new_password == confirm_password:
            if email:
                user = User.query.filter_by(email=email).first()
                if user:
                    user.password = generate_password_hash(new_password)
                    db.session.commit()

                    flash('Password reset successful! You can now login.', 'success')
                    return redirect(url_for('auth.login'))
                else:
                    flash('User account not found.', 'danger')
        else:
            flash('Passwords do not match.', 'danger')

    return render_template('auth/reset_password.html')
