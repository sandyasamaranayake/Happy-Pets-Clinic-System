# ==============================================================================
# Module: User Authentication & Security
# Developer: R.M.S.M. Samaranayake (Leader)
# JIRA Tasks: SCRUM-6 (Login UI), SCRUM-7 (Password Reset)
# ==============================================================================

import os
import secrets
import smtplib
import time
from email.message import EmailMessage
from flask import Blueprint, current_app, render_template, redirect, url_for, request, flash, session
from flask_login import login_user, logout_user, login_required, current_user
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash, check_password_hash
from models import db, User

# Blueprint setup for authentication module
auth_bp = Blueprint('auth', __name__, url_prefix='/auth')

# Mock store for OTP codes: email -> {'code', 'expires', 'tries'}
otp_store = {}
OTP_SECONDS = 10 * 60
OTP_TRIES = 5


def send_reset_otp_email(to_email, username, otp_code):
    sender_email = os.environ.get("MAIL_USERNAME")
    app_password = os.environ.get("MAIL_PASSWORD")

    if not sender_email or not app_password:
        raise ValueError("MAIL_USERNAME and MAIL_PASSWORD are not set in the .env file.")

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

    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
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
        # The email is the username the account was registered with.
        email = request.form.get('email', '').strip()
        user = User.query.filter_by(username=email).first()
        if user is None:
            flash('No account uses this email as its username. Please ask the clinic for help.', 'danger')
            return redirect(url_for('auth.forgot_password'))

        otp = f'{secrets.randbelow(900000) + 100000}'
        try:
            send_reset_otp_email(email, user.username, otp)
        except Exception as error:
            current_app.logger.error('Password reset email was not sent: %s', error)
            flash('The OTP email could not be sent. Please try again later or ask the clinic for help.', 'danger')
            return redirect(url_for('auth.forgot_password'))

        otp_store[email] = {'code': otp, 'expires': time.time() + OTP_SECONDS, 'tries': 0}
        flash(f'OTP sent to {email}. Please check your email inbox.', 'success')
        return redirect(url_for('auth.verify_otp', email=email))

    return render_template('auth/forgot_password.html')


@auth_bp.route('/verify-otp', methods=['GET', 'POST'])
def verify_otp():
    email = request.args.get('email', '')

    if request.method == 'POST':
        entry = otp_store.get(email)
        if entry and (entry['expires'] < time.time() or entry['tries'] >= OTP_TRIES):
            otp_store.pop(email, None)
            entry = None
        if entry is None:
            flash('This OTP has expired. Please request a new one.', 'danger')
            return redirect(url_for('auth.forgot_password'))

        entry['tries'] += 1
        if secrets.compare_digest(entry['code'].encode(), request.form.get('otp', '').strip().encode()):
            otp_store.pop(email, None)
            # Only this browser may now choose a new password, for this account only.
            session['password_reset'] = {'username': email, 'expires': time.time() + OTP_SECONDS}
            flash('OTP verified successfully! Please set a new password.', 'success')
            return redirect(url_for('auth.reset_password'))
        flash('Invalid OTP code. Please try again.', 'danger')

    return render_template('auth/verify_otp.html', email=email)


@auth_bp.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    reset = session.get('password_reset')
    user = None
    if reset and reset['expires'] >= time.time():
        user = User.query.filter_by(username=reset['username']).first()
    if user is None:
        session.pop('password_reset', None)
        flash('Please verify the OTP sent to your email first.', 'warning')
        return redirect(url_for('auth.forgot_password'))

    if request.method == 'POST':
        # Login ignores spaces around the password, so do the same here.
        new_password = request.form.get('password', '').strip()
        confirm_password = request.form.get('confirm_password', '').strip()

        if len(new_password) < 6:
            flash('New password must be at least 6 characters.', 'danger')
        elif new_password != confirm_password:
            flash('Passwords do not match.', 'danger')
        else:
            user.password = generate_password_hash(new_password)
            db.session.commit()
            session.pop('password_reset', None)
            flash('Password reset successful! You can now login.', 'success')
            return redirect(url_for('auth.login'))

    return render_template('auth/reset_password.html')
