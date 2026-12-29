import unittest
from datetime import date, timedelta
from unittest.mock import patch

from flask import Flask, g
from sqlalchemy import inspect, text
from werkzeug.security import generate_password_hash

from app import (
    PET_SPECIES,
    app as source_app,
    db,
    login_manager,
    meal_plan_for_pet,
    migrate_database_schema,
    seed_pets,
    seed_users,
    vaccine_schedule_for_pet,
)
from models import HealthRecord, Pet, PetPlannerProfile, User, VaccinationRecord


class PlannerRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.test_app = Flask(
            'planner_tests',
            root_path=source_app.root_path,
            template_folder=source_app.template_folder,
            static_folder=source_app.static_folder,
        )
        cls.test_app.config.update(
            SECRET_KEY=source_app.config['SECRET_KEY'],
            TESTING=True,
            SQLALCHEMY_DATABASE_URI='sqlite://',
            SQLALCHEMY_TRACK_MODIFICATIONS=False,
        )
        db.init_app(cls.test_app)
        login_manager.init_app(cls.test_app)
        for rule in source_app.url_map.iter_rules():
            if rule.endpoint == 'static':
                continue
            cls.test_app.add_url_rule(
                rule.rule,
                endpoint=rule.endpoint,
                view_func=source_app.view_functions[rule.endpoint],
                defaults=rule.defaults,
                methods=rule.methods,
                subdomain=rule.subdomain,
                strict_slashes=rule.strict_slashes,
            )
        with cls.test_app.app_context():
            if db.engine.url.database not in (None, '', ':memory:'):
                raise AssertionError('Planner tests must use an in-memory database.')

    def setUp(self):
        self.app_context = self.test_app.app_context()
        self.app_context.push()
        db.drop_all()
        db.create_all()

        self.staff = User(
            name='Clinic Staff',
            username='planner-test-staff',
            password='unused',
            role='Staff',
        )
        self.owner = User(
            name='Pet Owner',
            username='planner-test-owner',
            phone='555-0100',
            password='unused',
            role='Pet Owner',
        )
        self.other_owner = User(
            name='Pet Owner',
            username='planner-test-other-owner',
            phone='555-0101',
            password='unused',
            role='Pet Owner',
        )
        db.session.add_all([self.staff, self.owner, self.other_owner])
        db.session.flush()

        self.pet = Pet(
            owner_id=self.owner.id,
            age_recorded_on=date.today(),
            name='Milo',
            species='Dog',
            breed='Mixed breed',
            age_months=3,
            owner_name=self.owner.name,
            owner_phone='555-0100',
        )
        self.other_pet = Pet(
            owner_id=self.other_owner.id,
            age_recorded_on=date.today(),
            name='Luna',
            species='Cat',
            breed='Domestic shorthair',
            age_months=12,
            owner_name=self.other_owner.name,
            owner_phone='555-0101',
        )
        db.session.add_all([self.pet, self.other_pet])
        db.session.commit()

        self.staff_id = self.staff.id
        self.owner_id = self.owner.id
        self.other_owner_id = self.other_owner.id
        self.pet_id = self.pet.id
        self.other_pet_id = self.other_pet.id
        self.client = self.test_app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def sign_in(self, user_id):
        with self.client.session_transaction() as session:
            session['_user_id'] = str(user_id)
            session['_fresh'] = True

    def test_planner_reads_pet_and_saves_profile_and_vaccination(self):
        self.sign_in(self.staff_id)
        response = self.client.get(f'/planner?pet_id={self.pet_id}')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Milo', response.data)
        self.assertNotIn(b'Tommy', response.data)
        self.assertIn(b'6-8 weeks', response.data)

        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']

        response = self.client.post(
            f'/planner/pets/{self.pet_id}/profile',
            data={
                'csrf_token': csrf_token,
                'sex': 'Female',
                'weight_kg': '6.8',
                'temperature_c': '38.5',
                'next_vet_visit': '2027-01-15',
            },
        )
        self.assertEqual(response.status_code, 302)

        response = self.client.post(
            f'/planner/pets/{self.pet_id}/vaccinations',
            data={
                'csrf_token': csrf_token,
                'vaccine_code': 'dhpp_1',
                'administered_on': date.today().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 302)

        response = self.client.post(
            f'/planner/pets/{self.pet_id}/vaccinations',
            data={
                'csrf_token': csrf_token,
                'vaccine_code': 'dhpp_adult',
                'administered_on': date.today().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 302)

        response = self.client.get(f'/planner?pet_id={self.pet_id}')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'6.8 kg', response.data)
        self.assertIn(b'>Completed<', response.data)
        self.assertIn(b'class="recorded-indicator"', response.data)
        self.assertIn(b'<summary>Record next dose</summary>', response.data)
        self.assertEqual(PetPlannerProfile.query.filter_by(pet_id=self.pet_id).count(), 1)
        self.assertEqual(VaccinationRecord.query.filter_by(pet_id=self.pet_id).count(), 2)
        schedule, _ = vaccine_schedule_for_pet(self.pet)
        adult_dhpp = next(item for item in schedule if item['code'] == 'dhpp_adult')
        self.assertEqual(adult_dhpp['status'], 'Completed')
        self.assertEqual(adult_dhpp['next_status'], 'Upcoming')
        self.assertGreater(adult_dhpp['scheduled_on'], date.today())

    def test_pet_owner_cannot_view_another_owners_pet(self):
        self.sign_in(self.owner_id)
        own_pet_response = self.client.get(f'/planner?pet_id={self.pet_id}')
        other_pet_response = self.client.get(f'/planner?pet_id={self.other_pet_id}')
        forged_search_response = self.client.get(f'/planner?owner_id={self.staff_id}')

        self.assertEqual(own_pet_response.status_code, 200)
        self.assertEqual(other_pet_response.status_code, 404)
        self.assertEqual(forged_search_response.status_code, 200)
        self.assertNotIn(b'Update pet profile', own_pet_response.data)
        self.assertIn(f'value="{self.owner_id}"'.encode(), forged_search_response.data)
        self.assertIn(b'readonly aria-readonly="true"', forged_search_response.data)
        self.assertIn(b'Milo', forged_search_response.data)
        self.assertNotIn(b'Luna', forged_search_response.data)

        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        write_response = self.client.post(
            f'/planner/pets/{self.pet_id}/vaccinations',
            data={
                'csrf_token': csrf_token,
                'vaccine_code': 'dhpp_1',
                'administered_on': date.today().isoformat(),
            },
        )
        self.assertEqual(write_response.status_code, 403)

    def test_cat_has_no_dog_schedule_or_dog_vaccine_write(self):
        self.sign_in(self.staff_id)
        response = self.client.get(f'/planner?pet_id={self.other_pet_id}')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'FVRCP (1st Dose)', response.data)
        self.assertIn(b'Age-appropriate adult cat food', response.data)

        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        response = self.client.post(
            f'/planner/pets/{self.other_pet_id}/vaccinations',
            data={
                'csrf_token': csrf_token,
                'vaccine_code': 'dhpp_1',
                'administered_on': date.today().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(VaccinationRecord.query.filter_by(pet_id=self.other_pet_id).count(), 0)

    def test_empty_database_shows_empty_state(self):
        db.session.delete(self.pet)
        db.session.delete(self.other_pet)
        db.session.commit()
        self.sign_in(self.staff_id)

        response = self.client.get('/planner')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Search for a pet owner', response.data)

    def test_owner_downloads_report_for_own_pet_only(self):
        self.sign_in(self.owner_id)
        page = self.client.get(f'/planner?pet_id={self.pet_id}')
        self.assertIn(f'/planner/pets/{self.pet_id}/report.pdf'.encode(), page.data)

        response = self.client.get(f'/planner/pets/{self.pet_id}/report.pdf')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, 'application/pdf')
        self.assertTrue(response.data.startswith(b'%PDF-'))
        self.assertIn('attachment', response.headers['Content-Disposition'])
        self.assertIn(f'Milo-{self.pet_id}.pdf', response.headers['Content-Disposition'])

        other = self.client.get(f'/planner/pets/{self.other_pet_id}/report.pdf')
        self.assertEqual(other.status_code, 404)

    def test_report_requires_login(self):
        response = self.client.get(f'/planner/pets/{self.pet_id}/report.pdf')
        self.assertEqual(response.status_code, 302)

    def test_staff_can_download_report_for_every_species_and_sinhala_names(self):
        self.sign_in(self.staff_id)
        db.session.add(VaccinationRecord(
            pet_id=self.pet_id, vaccine_code='dhpp_1', administered_on=date.today(),
            recorded_by_user_id=self.staff_id,
        ))
        self.pet.name = '\u0dc3\u0dd6\u0da7\u0dd2'
        for species in PET_SPECIES:
            self.pet.species = species
            db.session.commit()
            with self.subTest(species=species):
                response = self.client.get(f'/planner/pets/{self.pet_id}/report.pdf')
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.data.startswith(b'%PDF-'))

    def test_meal_plan_follows_the_pets_current_age(self):
        self.assertEqual(self.pet.calculate_age_months(), 3)
        self.assertEqual(meal_plan_for_pet(self.pet)['life_stage'], 'Puppy / Kitten')
        self.pet.age_recorded_on = date.today() - timedelta(days=370)
        self.assertEqual(self.pet.calculate_age_months(), 15)
        self.assertEqual(meal_plan_for_pet(self.pet)['life_stage'], 'Adult Stage')

    def fresh_get(self, path):
        # setUp keeps one app context open, so drop Flask-Login's cached user
        # to make each request load the user from the session cookie.
        g.pop('_login_user', None)
        return self.client.get(path)

    def test_every_role_can_log_out_from_every_page(self):
        pages = {
            self.staff_id: ['/dashboard', '/planner', '/pet-list', '/register-pet'],
            self.owner_id: ['/dashboard', '/planner'],
        }
        for user_id, paths in pages.items():
            self.sign_in(user_id)
            for path in paths:
                with self.subTest(user_id=user_id, path=path):
                    self.assertIn(b'href="/auth/logout"', self.fresh_get(path).data)

            response = self.fresh_get('/auth/logout')
            self.assertEqual(response.headers['Location'], '/auth/logged-out')
            response = self.fresh_get('/auth/logged-out')
            self.assertIn(b'You Have Been Logged Out', response.data)
            self.assertIn(b'href="/auth/login"', response.data)
            for path in paths:
                response = self.fresh_get(path)
                self.assertEqual(response.status_code, 302)
                self.assertIn('/auth/login', response.headers['Location'])

    def test_search_finds_owner_by_login_username(self):
        self.sign_in(self.staff_id)
        response = self.client.get('/planner', query_string={'owner_query': 'planner-test-other-owner'})
        self.assertIn(b'Luna', response.data)
        self.assertNotIn(b'Milo', response.data)
        self.assertIn(b'<td>planner-test-other-owner</td>', response.data)

        response = self.client.get('/planner', query_string={'owner_query': '%'})
        self.assertIn(b'matched that ID, NIC, name or username', response.data)

        # Staff accounts never appear as pet owners.
        response = self.client.get('/planner', query_string={'owner_query': 'planner-test-staff'})
        self.assertIn(b'matched that ID, NIC, name or username', response.data)

    def test_search_finds_owner_by_nic(self):
        self.owner.nic, self.other_owner.nic = '199812345678', '981234567V'
        db.session.commit()
        self.sign_in(self.staff_id)
        for nic, found, other in (('199812345678', b'Milo', b'Luna'), ('981234567v', b'Luna', b'Milo')):
            with self.subTest(nic=nic):
                page = self.client.get('/planner', query_string={'owner_query': nic}).data
                self.assertIn(found, page)
                self.assertNotIn(other, page)
        self.assertEqual(self.client.get('/planner', query_string={'owner_query': '9' * 40}).status_code, 200)

    def test_sign_up_saves_the_nic_once(self):
        def sign_up(username, nic):
            return self.client.post('/auth/register', data={
                'name': 'New Owner', 'username': username, 'nic': nic, 'phone': '1', 'address': 'x', 'password': 'pw',
            }).headers['Location']
        self.assertEqual(sign_up('new-owner', ' 991234567v '), '/auth/login')
        self.assertEqual(User.query.filter_by(username='new-owner').one().nic, '991234567V')
        self.assertEqual(sign_up('copy', '991234567V'), '/auth/register')
        self.assertIn(b'An account with this NIC already exists', self.client.get('/auth/register').data)
        self.assertIsNone(User.query.filter_by(username='copy').first())

    def test_ai_and_settings_pages_open_for_every_role(self):
        for user_id in (self.staff_id, self.owner_id):
            self.sign_in(user_id)
            planner = self.fresh_get('/planner').data
            self.assertIn(b'href="/settings"', planner)
            dashboard = self.fresh_get('/dashboard').data
            for endpoint in ('ai.ai_page', 'settings.settings_page'):
                path = next(rule.rule for rule in self.test_app.url_map.iter_rules() if rule.endpoint == endpoint)
                self.assertIn(f'href="{path}"'.encode(), dashboard)
                self.assertEqual(self.fresh_get(path).status_code, 200, path)

    def save_visit(self, pet_id, **changes):
        self.client.get('/health-records')
        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        return self.client.post(f'/health-records/pets/{pet_id}', data={
            'csrf_token': csrf_token, 'visited_on': date.today().isoformat(), 'reason': 'Fever',
            'diagnosis': '<b>Tick fever</b>', 'treatment': 'Tablets', 'doctor_note': 'Rest\r\nCome back',
            **changes,
        }, follow_redirects=True)

    def test_staff_add_and_edit_health_records(self):
        self.sign_in(self.staff_id)
        page = self.save_visit(self.pet_id)
        for expected in (b'Health record saved', b'Fever', b'&lt;b&gt;Tick fever', b'Recorded by Clinic Staff'):
            self.assertIn(expected, page.data)
        record = HealthRecord.query.one()
        self.assertEqual((record.pet_id, record.doctor_note), (self.pet_id, 'Rest\nCome back'))

        self.save_visit(self.pet_id, record_id=str(record.id), reason='Check-up')
        self.assertEqual([item.reason for item in HealthRecord.query], ['Check-up'])
        self.assertEqual(self.save_visit(self.other_pet_id, record_id=str(record.id)).status_code, 404)

        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for bad in ({'visited_on': tomorrow}, {'visited_on': ''}, {'reason': ' '}, {'treatment': 'x' * 2001}):
            self.save_visit(self.pet_id, **bad)
        self.assertEqual(self.save_visit(self.pet_id, csrf_token='wrong').status_code, 400)
        self.assertEqual(HealthRecord.query.count(), 1)
        self.assertEqual(self.client.delete(f'/api/pets/{self.pet_id}').status_code, 409)

    def test_owner_reads_and_downloads_only_own_health_records(self):
        self.sign_in(self.staff_id)
        self.save_visit(self.pet_id, doctor_note='\u0db6\u0dd9\u0dc4\u0dd9\u0dad\n' + 'long note ' * 190)
        g.pop('_login_user', None)
        self.sign_in(self.owner_id)
        page = self.client.get('/health-records').data
        self.assertIn(b'Tick fever', page)
        self.assertNotIn(b'Add a visit', page)
        self.assertEqual(self.client.get(f'/health-records?pet_id={self.other_pet_id}').status_code, 404)
        self.assertEqual(self.save_visit(self.pet_id).status_code, 403)

        response = self.client.get(f'/health-records/pets/{self.pet_id}/report.pdf')
        self.assertEqual((response.status_code, response.data[:5]), (200, b'%PDF-'))
        self.assertIn(f'health-record-Milo-{self.pet_id}.pdf', response.headers['Content-Disposition'])
        self.assertEqual(self.client.get(f'/health-records/pets/{self.other_pet_id}/report.pdf').status_code, 404)

    def test_health_and_reports_menu_always_opens(self):
        for user_id in (self.staff_id, self.owner_id):
            self.sign_in(user_id)
            for path in ('/planner', '/health-records', '/reports'):
                with self.subTest(user_id=user_id, path=path):
                    page = self.fresh_get(path)
                    self.assertEqual(page.status_code, 200)
                    self.assertIn(b'href="/health-records', page.data)
                    self.assertIn(b'href="/reports', page.data)
                    self.assertNotIn(b'aria-disabled', page.data)
            self.assertIn(b'href="/health-records"', self.fresh_get('/dashboard').data)
        reports = self.fresh_get('/reports').data
        self.assertIn(f'/health-records/pets/{self.pet_id}/report.pdf'.encode(), reports)
        self.assertNotIn(b'Luna', reports)
        g.pop('_login_user', None)
        self.client.get('/auth/logout')
        for path in ('/health-records', '/reports'):
            self.assertIn('/auth/login', self.fresh_get(path).headers['Location'])

    def request_otp(self, email='planner-test-owner'):
        with patch('auth.routes.send_reset_otp_email') as send:
            page = self.client.post('/auth/forgot-password', data={'email': email}, follow_redirects=True)
        return page, send.call_args.args[2] if send.called else None

    def test_password_reset_with_otp(self):
        page, otp = self.request_otp()
        self.assertEqual(page.request.path, '/auth/verify-otp')
        self.assertIn(b'OTP sent to planner-test-owner', page.data)
        verify = '/auth/verify-otp?email=planner-test-owner'
        self.assertIn(b'Invalid OTP code', self.client.post(verify, data={'otp': '000000'}).data)
        page = self.client.post(verify, data={'otp': otp}, follow_redirects=True)
        self.assertEqual(page.request.path, '/auth/reset-password')

        def choose(password, confirm):
            return self.client.post('/auth/reset-password', data={'password': password, 'confirm_password': confirm})
        self.assertIn(b'at least 6 characters', choose('abc', 'abc').data)
        self.assertIn(b'do not match', choose('new-secret', 'other-secret').data)
        self.assertEqual(choose('new-secret', 'new-secret').headers['Location'], '/auth/login')
        response = self.client.post('/auth/login', data={'email': 'planner-test-owner', 'password': 'new-secret'})
        self.assertEqual(response.headers['Location'], '/dashboard')
        # Neither the OTP nor the reset page can be used a second time.
        self.assertEqual(self.client.post(verify, data={'otp': otp}).headers['Location'], '/auth/forgot-password')
        self.assertEqual(choose('again-secret', 'again-secret').headers['Location'], '/auth/forgot-password')

    def test_password_cannot_be_reset_without_the_otp(self):
        response = self.client.post(
            '/auth/reset-password?email=planner-test-owner',
            data={'password': 'hacked-1', 'confirm_password': 'hacked-1', 'email': 'planner-test-owner'},
        )
        self.assertEqual(response.headers['Location'], '/auth/forgot-password')
        self.assertEqual(db.session.get(User, self.owner_id).password, 'unused')

        _, otp = self.request_otp()
        verify = '/auth/verify-otp?email=planner-test-owner'
        for _ in range(5):
            self.client.post(verify, data={'otp': 'wrong'})
        self.assertEqual(self.client.post(verify, data={'otp': otp}).headers['Location'], '/auth/forgot-password')

        _, otp = self.request_otp()
        with patch('auth.routes.time.time', return_value=9e12):
            self.assertEqual(self.client.post(verify, data={'otp': otp}).headers['Location'], '/auth/forgot-password')

    def test_forgot_password_shows_why_no_email_was_sent(self):
        page, otp = self.request_otp('nobody@example.com')
        self.assertIsNone(otp)
        self.assertIn(b'No account uses this email', page.data)
        with patch.dict('os.environ', {'MAIL_USERNAME': '', 'MAIL_PASSWORD': ''}):
            page = self.client.post('/auth/forgot-password', data={'email': 'planner-test-owner'}, follow_redirects=True)
        self.assertEqual((page.status_code, page.request.path), (200, '/auth/forgot-password'))
        self.assertIn(b'The OTP email could not be sent', page.data)

    def test_ai_emergency_words_are_whole_words(self):
        self.sign_in(self.owner_id)
        with patch('ai_assistant.client', None):
            def urgency(message):
                return self.client.post('/ai-assistant/ask', json={'message': message}).get_json().get('urgency')
            for message in ('My dog is having a fit', 'she has FITS', 'He was poisoned', 'my cat can\u2019t breathe',
                            'two seizures today', 'hit by a car'):
                self.assertEqual(urgency(message), 'Emergency', message)
            for message in ('What are the benefits of dry food?', 'a new outfit for my cat', 'is she a misfit'):
                self.assertIsNone(urgency(message), message)

    def log_in(self, username, role, next_page):
        return self.client.post('/auth/login', data={
            'email': username, 'password': 'test-password', 'role': role, 'next': next_page,
        }).headers.get('Location')

    def test_login_returns_to_the_planner_search(self):
        for user in (self.staff, self.owner):
            user.password = generate_password_hash('test-password')
        db.session.commit()
        search = f'/planner?owner_query={self.owner_id}'

        response = self.client.get(search, follow_redirects=True)
        self.assertEqual(response.request.path, '/auth/login')
        self.assertIn(f'name="next" value="{search}"'.encode(), response.data)

        self.assertEqual(self.log_in(self.staff.username, 'Staff', search), search)
        self.assertEqual(self.log_in(self.owner.username, 'Pet Owner', '/planner'), '/planner')

        g.pop('_login_user', None)
        page = self.client.get('/planner')
        self.assertIn(b'Logged in as Pet Owner (planner-test-owner, Pet Owner)', page.data)
        self.assertIn(f'value="{self.owner_id}" readonly'.encode(), b' '.join(page.data.split()))
        self.assertIn(b'Milo', page.data)

    def test_login_ignores_unsafe_or_unusable_return_pages(self):
        self.staff.password = generate_password_hash('test-password')
        db.session.commit()
        for target in (
            '', 'https://evil.example/', '//evil.example/', '/\\evil.example', '/\t/evil.example',
            'javascript:alert(1)', '/auth/logout', '/no-such-page',
            f'/planner/pets/{self.pet_id}/vaccinations',
        ):
            with self.subTest(target=target):
                self.assertEqual(self.log_in(self.staff.username, 'Staff', target), '/dashboard')

    def register(self, **changes):
        page = self.client.get('/register-pet')
        self.assertEqual(page.status_code, 200)
        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        return self.client.post('/register-pet', data={
            'csrf_token': csrf_token, 'pet_name': 'Buddy', 'species': 'Dog', 'breed': 'Labrador',
            'dob': '', 'age_months': '4', 'gender': 'Male', 'weight': '6.5',
            'owner_id': str(self.owner_id), 'owner_name': 'Pet Owner', 'owner_nic': '981234567v',
            'phone_number': '555-0100',
            **changes,
        })

    def test_registered_pet_opens_in_the_planner(self):
        self.sign_in(self.staff_id)
        self.assertEqual(self.register().status_code, 302)
        pet = Pet.query.filter_by(name='Buddy').one()
        self.assertEqual((pet.owner_id, pet.age_months, pet.pet_code), (self.owner_id, 4, f'PT-{pet.id:03d}'))
        self.assertEqual(pet.owner_nic, '981234567V')
        found = self.client.get('/api/pets?search=981234567v').get_json()
        self.assertEqual([(row['name'], row['owner_nic']) for row in found], [('Buddy', '981234567V')])

        page = self.client.get(f'/planner?pet_id={pet.id}').data
        for expected in (b'Buddy', b'4 Months', b'6.5 kg', b'Male', b'DHPP (1st Dose)'):
            self.assertIn(expected, page)
        self.assertIn(b'Buddy', self.client.get(f'/planner?owner_query={self.owner_id}&pet_id={pet.id}').data)
        self.assertEqual(self.client.get(f'/planner/pets/{pet.id}/report.pdf').status_code, 200)

    def test_date_of_birth_sets_the_age_and_the_vaccine_dates(self):
        self.sign_in(self.staff_id)
        born = date.today() - timedelta(days=60)
        self.assertEqual(self.register(dob=born.isoformat(), age_months='').status_code, 302)
        pet = Pet.query.filter_by(name='Buddy').one()
        self.assertIn(pet.calculate_age_months(), (1, 2))
        schedule, _ = vaccine_schedule_for_pet(pet)
        self.assertEqual(schedule[0]['scheduled_on'], born + timedelta(days=42))

    def test_invalid_pet_registration_is_rejected(self):
        self.sign_in(self.staff_id)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for changes, message in (
            ({'owner_id': ''}, b'Choose the Pet Owner account'),
            ({'owner_id': str(self.staff_id)}, b'Choose the Pet Owner account'),
            ({'age_months': ''}, b'Enter the date of birth, or the age in months'),
            ({'age_months': '-1'}, b'Enter the date of birth, or the age in months'),
            ({'dob': tomorrow}, b'Enter a valid date of birth'),
            ({'dob': 'not-a-date'}, b'Enter a valid date of birth'),
            ({'species': 'Dragon'}, b'Choose a supported animal species'),
            ({'weight': 'heavy'}, b'Weight must be a number'),
            ({'weight': 'nan'}, b'Weight must be a number'),
            ({'pet_name': ' '}, b'Enter the pet name'),
            ({'owner_nic': ''}, b'Enter the owner NIC'),
        ):
            with self.subTest(changes=changes):
                response = self.register(**changes)
                self.assertEqual(response.status_code, 400)
                self.assertIn(message, response.data)
        self.assertEqual(self.register(csrf_token='wrong').status_code, 400)
        self.assertEqual(Pet.query.count(), 2)

    def test_pet_owner_cannot_use_staff_pet_pages(self):
        self.sign_in(self.owner_id)
        for path in ('/register-pet', '/pet-list', '/api/pets'):
            self.assertEqual(self.client.get(path).status_code, 403, path)
        self.assertEqual(self.client.put(f'/api/pets/{self.pet_id}', json={'name': 'X'}).status_code, 403)
        self.assertEqual(self.client.delete(f'/api/pets/{self.other_pet_id}').status_code, 403)
        self.assertEqual(Pet.query.count(), 2)

    def test_pet_list_finds_pets_by_owner_id(self):
        self.sign_in(self.staff_id)
        def names(search):
            return [pet['name'] for pet in self.client.get('/api/pets', query_string={'search': search}).get_json()]
        self.assertEqual(names(''), ['Milo', 'Luna'])
        self.assertEqual(names(f'#{self.owner_id}'), ['Milo'])
        self.assertEqual(names(f'#{self.other_owner_id}'), ['Luna'])
        self.assertEqual(names('luna'), ['Luna'])

    def test_pet_list_edit_links_owner_and_keeps_unchanged_age(self):
        self.sign_in(self.staff_id)
        recorded_on = date.today() - timedelta(days=370)
        self.pet.age_recorded_on, self.pet.owner_id = recorded_on, None
        db.session.commit()
        url = f'/api/pets/{self.pet_id}'

        response = self.client.put(url, json={'breed': 'Labrador', 'age_months': '15', 'owner_id': str(self.owner_id)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['age_months'], 15)
        pet = db.session.get(Pet, self.pet_id)
        self.assertEqual((pet.breed, pet.owner_id, pet.age_months, pet.age_recorded_on), ('Labrador', self.owner_id, 3, recorded_on))

        self.client.put(url, json={'age_months': '20'})
        self.assertEqual((pet.age_months, pet.age_recorded_on), (20, date.today()))
        for bad in ({'owner_id': self.staff_id}, {'age_months': 'x'}, {'name': ''}, {'pet_type': ''}, {'status': 'Gone'}):
            self.assertEqual(self.client.put(url, json=bad).status_code, 400, bad)

    def test_pet_with_vaccination_records_cannot_be_deleted(self):
        self.sign_in(self.staff_id)
        db.session.add_all([
            VaccinationRecord(pet_id=self.pet_id, vaccine_code='dhpp_1', administered_on=date.today()),
            PetPlannerProfile(pet_id=self.other_pet_id, sex='Female'),
        ])
        db.session.commit()
        response = self.client.delete(f'/api/pets/{self.pet_id}')
        self.assertEqual(response.status_code, 409)
        self.assertIn('Inactive', response.get_json()['error'])
        self.assertEqual(self.client.delete(f'/api/pets/{self.other_pet_id}').status_code, 200)
        self.assertEqual([pet.name for pet in Pet.query], ['Milo'])
        self.assertEqual(PetPlannerProfile.query.count(), 0)

    def test_old_pet_table_gets_the_new_columns(self):
        for table in ('vaccination_record', 'pet_planner_profile', 'pet'):
            db.session.execute(text(f'DROP TABLE {table}'))
        db.session.execute(text(
            'CREATE TABLE pet (id INTEGER PRIMARY KEY, name VARCHAR(100) NOT NULL, species VARCHAR(50) NOT NULL, '
            'breed VARCHAR(100), age_months INTEGER NOT NULL, owner_name VARCHAR(100) NOT NULL, '
            'owner_phone VARCHAR(20) NOT NULL, created_at DATETIME)'
        ))
        db.session.execute(text("INSERT INTO pet VALUES (7, 'Old', 'Cat', NULL, 5, 'Pet Owner', '555-0100', '2026-12-01 10:00:00')"))
        db.session.commit()
        db.create_all()
        migrate_database_schema()
        migrate_database_schema()
        pet = db.session.get(Pet, 7)
        self.assertEqual((pet.name, pet.pet_code, pet.status, pet.owner_id), ('Old', 'PT-007', 'Active', self.owner_id))

    def test_database_from_main_links_pets_by_owner_nic(self):
        for table in ('vaccination_record', 'pet_planner_profile', 'pet', 'user'):
            db.session.execute(text(f'DROP TABLE "{table}"'))
        for statement in (
            'CREATE TABLE user (id INTEGER PRIMARY KEY, name VARCHAR(100), username VARCHAR(50) UNIQUE, '
            'nic VARCHAR(20) UNIQUE, phone VARCHAR(15), address VARCHAR(200), password VARCHAR(200), role VARCHAR(20))',
            'CREATE TABLE pet (id INTEGER PRIMARY KEY, pet_code VARCHAR(20) UNIQUE, name VARCHAR(100), species VARCHAR(50), '
            'breed VARCHAR(100), dob VARCHAR(20), age_months INTEGER, gender VARCHAR(20), weight FLOAT, '
            'color_markings VARCHAR(150), owner_name VARCHAR(100), owner_nic VARCHAR(20), owner_phone VARCHAR(30), '
            'email VARCHAR(120), emergency_contact VARCHAR(30), address VARCHAR(250), preferred_vet VARCHAR(100), '
            'status VARCHAR(20), created_at DATETIME)',
            "INSERT INTO user VALUES (1, 'A', 'a', '981234567v', '1', '', 'x', 'Pet Owner'), "
            "(2, 'B', 'b', '199812345678', '2', '', 'x', 'Doctor')",
            "INSERT INTO pet (id, pet_code, name, species, breed, age_months, owner_name, owner_nic, owner_phone, created_at) VALUES "
            "(1, 'PT-001', 'Linked', 'Dog', 'x', 3, 'A', '981234567V', '9', '2026-12-28 10:00:00'), "
            "(2, 'PT-002', 'Doctor NIC', 'Dog', 'x', 3, 'B', '199812345678', '9', '2026-12-28 10:00:00'), "
            "(3, 'PT-003', 'No NIC', 'Dog', 'x', 3, 'C', NULL, '9', '2026-12-28 10:00:00')",
        ):
            db.session.execute(text(statement))
        db.session.commit()
        db.create_all()
        migrate_database_schema()
        migrate_database_schema()
        self.assertEqual([pet.owner_id for pet in Pet.query.order_by(Pet.id)], [1, None, None])

    def test_demo_owner_has_a_pet_in_the_planner(self):
        VaccinationRecord.query.delete()
        Pet.query.delete()
        db.session.commit()
        seed_users()
        seed_pets()
        owner = User.query.filter_by(username='owner').one()
        self.assertEqual([pet.name for pet in owner.pets], ['Tommy'])

        # An earlier version saved the demo pet without an owner.
        owner.pets[0].owner = None
        db.session.commit()
        seed_pets()
        self.assertEqual([pet.name for pet in owner.pets], ['Tommy'])
        self.assertEqual(Pet.query.count(), 5)

    def test_owner_without_pets_gets_a_register_button(self):
        self.pet.owner_id = self.other_owner_id
        db.session.commit()
        self.sign_in(self.staff_id)
        register = f'href="/register-pet?owner_id={self.owner_id}"'.encode()
        for path in ('/planner', '/health-records', '/reports'):
            page = self.client.get(path).data
            self.assertIn(register, page)
            self.assertIn(f'href="{path}?owner_id={self.other_owner_id}&amp;owner_query="'.encode(), page)
            self.assertIn(b'has no registered pets yet', self.client.get(f'{path}?owner_id={self.owner_id}').data)
        self.assertIn(f'savedValues = {{"owner_id": "{self.owner_id}"}}'.encode(),
                      self.client.get(f'/register-pet?owner_id={self.owner_id}').data)
        self.assertEqual(self.client.get(f'/register-pet?owner_id={self.staff_id}').status_code, 200)

    def test_planner_requires_login(self):
        self.assertEqual(self.client.get('/planner').status_code, 302)

    def test_dashboard_links_to_planner_for_pet_owners(self):
        self.sign_in(self.owner_id)
        response = self.client.get('/dashboard')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'View Planners', response.data)
        self.assertIn(b'href="/planner"', response.data)

    def test_dashboard_links_to_pet_registration_for_staff(self):
        self.sign_in(self.staff_id)
        response = self.client.get('/dashboard')

        self.assertEqual(response.status_code, 200)
        self.assertIn(b'href="/register-pet"', response.data)

    def test_planner_searches_by_owner_id_and_owner_is_restricted_to_self(self):
        self.sign_in(self.staff_id)
        response = self.client.get(f'/planner?owner_id={self.owner_id}')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Milo', response.data)
        self.assertNotIn(b'Luna', response.data)
        self.assertIn(b'Pet Owner ID', response.data)

    def test_staff_can_search_owner_by_name_and_choose_duplicate_by_id(self):
        self.sign_in(self.staff_id)
        query = 'Pet Owner'

        planner_response = self.client.get(
            '/planner',
            query_string={'owner_query': query},
        )
        self.assertEqual(planner_response.status_code, 200)
        self.assertIn(f'#{self.owner_id}'.encode(), planner_response.data)
        self.assertIn(f'#{self.other_owner_id}'.encode(), planner_response.data)

        selected_planner = self.client.get(
            '/planner',
            query_string={'owner_query': query, 'owner_id': self.other_owner_id},
        )
        self.assertEqual(selected_planner.status_code, 200)
        self.assertIn(b'Luna', selected_planner.data)
        self.assertNotIn(b'Milo', selected_planner.data)

    def test_admin_can_access_staff_pet_routes(self):
        admin = User(
            name='Clinic Admin',
            username='planner-test-admin',
            password='unused',
            role='Admin',
        )
        db.session.add(admin)
        db.session.commit()
        self.client = self.test_app.test_client()
        self.sign_in(admin.id)

        self.assertEqual(self.client.get('/register-pet').status_code, 200)
        self.assertEqual(self.client.get('/pet-list').status_code, 200)
        self.assertEqual(self.client.get('/planner').status_code, 200)

        doctor = User(
            name='Clinic Doctor',
            username='planner-test-doctor',
            password='unused',
            role='Doctor',
        )
        db.session.add(doctor)
        db.session.commit()
        self.client = self.test_app.test_client()
        self.sign_in(doctor.id)
        self.assertEqual(self.client.get('/pet-list').status_code, 200)
        self.assertEqual(self.client.get('/planner').status_code, 200)

    def test_profile_update_rejects_missing_csrf_token(self):
        self.sign_in(self.staff_id)
        response = self.client.post(
            f'/planner/pets/{self.pet_id}/profile',
            data={'sex': 'Male'},
        )
        self.assertEqual(response.status_code, 400)

    def test_public_registration_cannot_grant_a_clinic_role(self):
        response = self.client.post(
            '/auth/register',
            data={
                'name': 'Self-Assigned Admin',
                'username': 'not-an-admin',
                'phone': '555-0188',
                'address': 'Clinic Street',
                'password': 'password123',
                'role': 'Admin',
            },
        )

        self.assertEqual(response.status_code, 302)
        user = User.query.filter_by(username='not-an-admin').one()
        self.assertEqual(user.role, 'Pet Owner')

    def test_existing_database_schema_migration_is_safe(self):
        migrate_database_schema()
        columns = {column['name'] for column in inspect(db.engine).get_columns('pet')}
        record_columns = {
            column['name']
            for column in inspect(db.engine).get_columns('vaccination_record')
        }

        self.assertIn('owner_id', columns)
        self.assertIn('age_recorded_on', columns)
        self.assertIn('next_due_on', record_columns)


if __name__ == '__main__':
    unittest.main()
