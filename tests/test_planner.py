import unittest
from datetime import date, timedelta

from flask import Flask, g
from sqlalchemy import inspect
from werkzeug.security import check_password_hash, generate_password_hash

from app import (
    PET_SPECIES,
    app as source_app,
    current_age_months,
    db,
    login_manager,
    meal_plan_for_pet,
    migrate_database_schema,
    vaccine_schedule_for_pet,
)
from models import Pet, PetPlannerProfile, User, VaccinationRecord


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
        self.assertIn(b'>Done<', response.data)
        self.assertIn(b'class="recorded-indicator"', response.data)
        self.assertIn(b'<summary>Record next dose</summary>', response.data)
        self.assertEqual(PetPlannerProfile.query.filter_by(pet_id=self.pet_id).count(), 1)
        self.assertEqual(VaccinationRecord.query.filter_by(pet_id=self.pet_id).count(), 2)
        schedule, _ = vaccine_schedule_for_pet(self.pet)
        adult_dhpp = next(item for item in schedule if item['code'] == 'dhpp_adult')
        self.assertEqual(adult_dhpp['status'], 'Done')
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
        self.assertIn(b'FVRCP - first dose', response.data)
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
        self.assertEqual(current_age_months(self.pet), 3)
        self.assertEqual(meal_plan_for_pet(self.pet)['life_stage'], 'Puppy / Kitten')
        self.pet.age_recorded_on = date.today() - timedelta(days=370)
        self.assertEqual(current_age_months(self.pet), 15)
        self.assertEqual(meal_plan_for_pet(self.pet)['life_stage'], 'Adult Stage')

    def test_editing_a_pet_keeps_its_age_unless_the_age_is_changed(self):
        self.sign_in(self.staff_id)
        recorded_on = date.today() - timedelta(days=370)
        self.pet.age_recorded_on = recorded_on
        db.session.commit()

        page = self.client.get(f'/pets/{self.pet_id}/edit')
        self.assertIn(b'value="15"', page.data)
        self.assertIn(b'15 months', self.client.get(f'/pets?owner_id={self.owner_id}').data)

        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        form = {
            'csrf_token': csrf_token, 'name': 'Milo', 'species': 'Dog', 'breed': 'Labrador',
            'owner_id': str(self.owner_id), 'age_months': '15',
        }
        self.client.post(f'/pets/{self.pet_id}/edit', data=form)
        pet = db.session.get(Pet, self.pet_id)
        self.assertEqual((pet.breed, pet.age_months, pet.age_recorded_on), ('Labrador', 3, recorded_on))

        self.client.post(f'/pets/{self.pet_id}/edit', data={**form, 'age_months': '20'})
        pet = db.session.get(Pet, self.pet_id)
        self.assertEqual((pet.age_months, pet.age_recorded_on), (20, date.today()))

    def fresh_get(self, path):
        # setUp keeps one app context open, so drop Flask-Login's cached user
        # to make each request load the user from the session cookie.
        g.pop('_login_user', None)
        return self.client.get(path)

    def test_every_role_can_log_out_from_every_page(self):
        pages = {
            self.staff_id: ['/dashboard', '/planner', '/pets', '/pets/new', f'/pets/{self.pet_id}/edit'],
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
        for path in ('/planner', '/pets'):
            with self.subTest(path=path):
                response = self.client.get(path, query_string={'owner_query': 'planner-test-other-owner'})
                self.assertIn(b'Luna', response.data)
                self.assertNotIn(b'Milo', response.data)
                self.assertIn(b'<td>planner-test-other-owner</td>', response.data)

                response = self.client.get(path, query_string={'owner_query': '%'})
                self.assertIn(b'matched that ID, name or username', response.data)

        # Staff accounts never appear as pet owners.
        response = self.client.get('/planner', query_string={'owner_query': 'planner-test-staff'})
        self.assertIn(b'matched that ID, name or username', response.data)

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

    def test_planner_requires_login(self):
        self.assertEqual(self.client.get('/planner').status_code, 302)

    def test_staff_can_register_pet_and_open_its_planner(self):
        self.sign_in(self.staff_id)
        response = self.client.get('/pets/new')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Register a pet', response.data)

        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        response = self.client.post(
            '/pets/new',
            data={
                'csrf_token': csrf_token,
                'name': 'Buddy',
                'species': 'Dog',
                'breed': 'Labrador',
                'owner_id': str(self.owner_id),
                'age_months': '4',
            },
        )

        pet = Pet.query.filter_by(name='Buddy').one()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, f'/planner?pet_id={pet.id}')
        self.assertEqual(pet.species, 'Dog')
        self.assertEqual(pet.owner_id, self.owner_id)

    def test_staff_can_create_owner_account_while_registering_pet(self):
        self.sign_in(self.staff_id)
        self.client.get('/pets/new')
        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']

        response = self.client.post(
            '/pets/new',
            data={
                'csrf_token': csrf_token,
                'name': 'New Owner Pet',
                'species': 'Cat',
                'age_months': '2',
                'owner_mode': 'new',
                'owner_name': 'New Pet Owner',
                'owner_username': 'new-pet-owner',
                'owner_phone': '555-0199',
                'owner_password': 'owner-pass-123',
                'owner_password_confirm': 'owner-pass-123',
            },
        )

        owner = User.query.filter_by(username='new-pet-owner').one()
        pet = Pet.query.filter_by(name='New Owner Pet').one()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.location, f'/planner?pet_id={pet.id}')
        self.assertEqual(owner.role, 'Pet Owner')
        self.assertEqual(owner.name, 'New Pet Owner')
        self.assertEqual(owner.phone, '555-0199')
        self.assertTrue(check_password_hash(owner.password, 'owner-pass-123'))
        self.assertNotEqual(owner.password, 'owner-pass-123')
        self.assertEqual(pet.owner_id, owner.id)

    def test_new_owner_account_requires_unique_username_and_matching_passwords(self):
        self.sign_in(self.staff_id)
        self.client.get('/pets/new')
        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        response = self.client.post(
            '/pets/new',
            data={
                'csrf_token': csrf_token,
                'name': 'Unlinked Pet',
                'species': 'Dog',
                'age_months': '3',
                'owner_mode': 'new',
                'owner_name': 'Duplicate Username',
                'owner_username': self.owner.username,
                'owner_password': 'owner-pass-123',
                'owner_password_confirm': 'different-pass-123',
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b'That username is already registered', response.data)
        self.assertIn(b'passwords do not match', response.data)
        self.assertIsNone(Pet.query.filter_by(name='Unlinked Pet').first())

    def test_pet_owner_cannot_register_pet_or_access_pet_list(self):
        self.sign_in(self.owner_id)
        self.assertEqual(self.client.get('/pets/new').status_code, 403)
        self.assertEqual(self.client.get('/pets?owner_id=2').status_code, 403)
        self.assertEqual(self.client.get(f'/pets/{self.pet_id}/edit').status_code, 403)

    def test_invalid_pet_registration_is_rejected(self):
        self.client = self.test_app.test_client()
        self.sign_in(self.staff_id)
        response = self.client.get('/pets/new')
        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        response = self.client.post(
            '/pets/new',
            data={
                'csrf_token': csrf_token,
                'name': 'Invalid Age',
                'species': 'Dog',
                'owner_id': str(self.owner_id),
                'age_months': '-1',
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(b'Age must be between 0 and 600 months', response.data)
        self.assertIsNone(Pet.query.filter_by(name='Invalid Age').first())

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
        self.assertIn(b'href="/pets/new"', response.data)

    def test_staff_searches_pet_list_by_owner_id_and_edits_pet(self):
        self.sign_in(self.staff_id)
        response = self.client.get(f'/pets?owner_id={self.owner_id}')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'Milo', response.data)
        self.assertNotIn(b'Luna', response.data)
        self.assertIn(b'Owner ID', response.data)
        self.assertIn(f'#{self.owner_id}'.encode(), response.data)

        response = self.client.get(f'/pets?owner_id={self.staff_id}')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'No pet owner was found', response.data)

        response = self.client.get(f'/pets/{self.pet_id}/edit')
        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as session:
            csrf_token = session['planner_csrf_token']
        response = self.client.post(
            f'/pets/{self.pet_id}/edit',
            data={
                'csrf_token': csrf_token,
                'name': 'Milo Updated',
                'species': 'Dog',
                'breed': 'Labrador',
                'owner_id': str(self.owner_id),
                'age_months': '4',
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(db.session.get(Pet, self.pet_id).name, 'Milo Updated')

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

        pet_list_response = self.client.get('/pets', query_string={'owner_query': query})
        self.assertEqual(pet_list_response.status_code, 200)
        self.assertIn(f'#{self.owner_id}'.encode(), pet_list_response.data)
        self.assertIn(f'#{self.other_owner_id}'.encode(), pet_list_response.data)
        self.assertIn(b'Duplicate names are listed separately', pet_list_response.data)

        selected_pet_list = self.client.get(
            '/pets',
            query_string={'owner_query': query, 'owner_id': self.other_owner_id},
        )
        self.assertIn(b'Luna', selected_pet_list.data)
        self.assertNotIn(b'Milo', selected_pet_list.data)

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

        self.assertEqual(self.client.get('/pets/new').status_code, 200)
        self.assertEqual(self.client.get('/pets').status_code, 200)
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
        self.assertEqual(self.client.get('/pets').status_code, 200)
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
