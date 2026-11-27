"""Page and form tests. Needs the Django test runner: python manage.py test"""
import json
from datetime import timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from momanyi.gps import make_token
from momanyi.models import County, Measurement, SubCounty, Tree, TreeEvent, TreeSpecies


class BaseCase(TestCase):

    def setUp(self):
        cache.clear()
        self.county = County.objects.create(name='Nakuru')
        self.other_county = County.objects.create(name='Kiambu')
        self.sub = SubCounty.objects.create(county=self.county, name='Njoro')
        self.other_sub = SubCounty.objects.create(county=self.other_county, name='Limuru')
        self.species = TreeSpecies.objects.create(name='Grevillea', wood_density=0.55)
        self.user = User.objects.create_user('amina', password='pass-12345', first_name='Amina', last_name='Wanjiru')
        self.other = User.objects.create_user('peter', password='pass-12345')
        self.staff = User.objects.create_user('admin1', password='pass-12345', is_staff=True, is_superuser=True)

    def payload(self, **overrides):
        data = {
            'species_name': self.species.name, 'county': self.county.pk, 'subcounty': self.sub.pk,
            'plot_name': 'Block A', 'forest_category': 'afforestation', 'tree_status': 'alive',
            'latitude': '-0.303100', 'longitude': '36.080000',
            'contributor_type': 'individual', 'contributor_name': 'Wanjiku Kamau',
        }
        data.update(overrides)
        if 'gps_token' not in overrides:       # a location captured by the GPS, as the page would send it
            data['gps_token'] = make_token(
                self.user.pk, float(data['latitude']), float(data['longitude']), 5.0)
        return data

    def make_tree(self, **extra):
        fields = dict(
            species=self.species, county=self.county, subcounty=self.sub,
            latitude='-0.303100', longitude='36.080000', plot_name='Block A',
            forest_category='afforestation', tree_status='alive',
            contributor_type='individual', contributor_name='Wanjiku Kamau',
            registered_by=self.user, planting_date=timezone.localdate() - timedelta(days=800))
        fields.update(extra)
        return Tree.objects.create(**fields)


class RegistrationTests(BaseCase):

    def test_login_required(self):
        response = self.client.get(reverse('tree_registration'))
        self.assertEqual(response.status_code, 302)
        self.assertIn('/accounts/login/', response['Location'])

    def test_form_page_loads(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('tree_registration'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Nakuru')
        self.assertContains(response, 'Grevillea')

    def test_successful_registration_credits_typed_name(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('tree_registration'), self.payload())
        tree = Tree.objects.get()
        self.assertRedirects(response, reverse('tree_detail', args=[tree.tree_id]))
        self.assertEqual(tree.contributor_name, 'Wanjiku Kamau')
        self.assertEqual(tree.registered_by, self.user)
        self.assertEqual(tree.verification_status, 'pending')
        self.assertTrue(TreeEvent.objects.filter(tree=tree, event_type='registered').exists())

    def test_initial_measurement_is_saved(self):
        self.client.force_login(self.user)
        self.client.post(reverse('tree_registration'), self.payload(initial_dbh='12.5', initial_height='6'))
        measurement = Measurement.objects.get()
        self.assertEqual(measurement.dbh_cm, 12.5)
        self.assertEqual(measurement.height_m, 6)

    def test_subcounty_from_another_county_is_rejected(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('tree_registration'), self.payload(subcounty=self.other_sub.pk))
        self.assertEqual(Tree.objects.count(), 0)
        self.assertEqual(response.status_code, 200)

    def test_duplicate_location_is_rejected(self):
        self.make_tree()
        self.client.force_login(self.user)
        self.client.post(reverse('tree_registration'), self.payload())
        self.assertEqual(Tree.objects.count(), 1)

    def test_location_outside_kenya_is_rejected(self):
        self.client.force_login(self.user)
        self.client.post(reverse('tree_registration'), self.payload(latitude='51.5', longitude='-0.12'))
        self.assertEqual(Tree.objects.count(), 0)

    def test_missing_species_is_rejected(self):
        self.client.force_login(self.user)
        self.client.post(reverse('tree_registration'), self.payload(species_name=''))
        self.assertEqual(Tree.objects.count(), 0)

    def test_height_without_diameter_is_rejected(self):
        self.client.force_login(self.user)
        self.client.post(reverse('tree_registration'), self.payload(initial_height='6'))
        self.assertEqual(Tree.objects.count(), 0)

    def test_failed_form_keeps_what_was_typed(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('tree_registration'), self.payload(species_name='', plot_name='My plot'))
        self.assertContains(response, 'My plot')


class AjaxTests(BaseCase):

    def post_json(self, lat, lng, accuracy=5, age=2):
        return self.client.post(
            reverse('check_coordinate_availability'),
            data=json.dumps({'latitude': lat, 'longitude': lng, 'accuracy': accuracy, 'age_seconds': age}),
            content_type='application/json')

    def test_requires_login(self):
        self.assertEqual(self.post_json('-0.3', '36.08').status_code, 401)

    def test_free_location(self):
        self.client.force_login(self.user)
        data = self.post_json('-0.3031', '36.08').json()
        self.assertTrue(data['available'])

    def test_taken_location(self):
        self.make_tree()
        self.client.force_login(self.user)
        data = self.post_json('-0.3031', '36.08').json()
        self.assertFalse(data['available'])

    def test_nearby_tree_gives_a_warning_but_is_allowed(self):
        self.make_tree()
        self.client.force_login(self.user)
        data = self.post_json('-0.30315', '36.08').json()   # about 5 m away
        self.assertTrue(data['available'])
        self.assertEqual(data['status'], 'warning')

    def test_outside_kenya(self):
        self.client.force_login(self.user)
        self.assertFalse(self.post_json('51.5', '-0.12').json()['available'])

    def test_get_is_not_allowed(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('check_coordinate_availability')).status_code, 405)

    def test_subcounties_endpoint(self):
        data = self.client.get(reverse('get_subcounties'), {'county_id': self.county.pk}).json()
        self.assertEqual([s['name'] for s in data['subcounties']], ['Njoro'])

    def test_subcounties_endpoint_without_county(self):
        self.assertEqual(self.client.get(reverse('get_subcounties')).json(), {'subcounties': []})


class PageTests(BaseCase):

    PUBLIC_PAGES = ['index', 'about', 'methodology', 'dashboard', 'carbon_score',
                    'oxygen_index', 'rankings', 'forest_map', 'login', 'signup']

    def test_public_pages_load_with_no_data(self):
        for name in self.PUBLIC_PAGES:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_public_pages_load_with_data(self):
        tree = self.make_tree()
        Measurement.objects.create(tree=tree, dbh_cm=14, height_m=8)
        self.make_tree(latitude='-0.304000', forest_category='existing')
        for name in self.PUBLIC_PAGES:
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_carbon_page_shows_the_contributor_and_tree(self):
        tree = self.make_tree()
        response = self.client.get(reverse('carbon_score'))
        self.assertContains(response, tree.tree_id)
        self.assertContains(response, 'Wanjiku Kamau')

    def test_filter_by_search_text(self):
        self.make_tree()
        response = self.client.get(reverse('carbon_score'), {'q': 'zzz-nothing'})
        self.assertContains(response, 'No trees match')

    def test_rankings_filter_by_type(self):
        self.make_tree()
        self.make_tree(latitude='-0.304000', contributor_type='institution', contributor_name='Green School')
        response = self.client.get(reverse('rankings'), {'type': 'institution'})
        self.assertContains(response, 'Green School')
        self.assertNotContains(response, 'Wanjiku Kamau')

    def test_dead_trees_are_not_in_the_scores(self):
        self.make_tree(tree_status='dead')
        response = self.client.get(reverse('carbon_score'))
        self.assertContains(response, 'No trees match')

    def test_unknown_page_returns_404(self):
        self.assertEqual(self.client.get('/no-such-page/').status_code, 404)

    def test_logged_in_user_sees_logout_form(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('index'))
        self.assertContains(response, reverse('logout'))

class TreeDetailTests(BaseCase):

    def test_detail_page_loads(self):
        tree = self.make_tree()
        response = self.client.get(reverse('tree_detail', args=[tree.tree_id]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Grevillea')

    def test_detail_page_with_a_measurement_that_has_no_recorder(self):
        tree = self.make_tree()
        Measurement.objects.create(tree=tree, dbh_cm=14, height_m=8, measured_by=None)
        response = self.client.get(reverse('tree_detail', args=[tree.tree_id]))
        self.assertEqual(response.status_code, 200)

    def test_unknown_tree_is_404(self):
        self.assertEqual(self.client.get(reverse('tree_detail', args=['TREE-NOPE'])).status_code, 404)

    def test_owner_can_add_measurement(self):
        tree = self.make_tree()
        self.client.force_login(self.user)
        self.client.post(reverse('add_measurement', args=[tree.tree_id]),
                         {'measured_on': timezone.localdate().isoformat(), 'dbh_cm': '18.5', 'height_m': '9'})
        self.assertEqual(tree.measurements.count(), 1)
        self.assertTrue(TreeEvent.objects.filter(tree=tree, event_type='measured').exists())

    def test_other_user_cannot_add_measurement(self):
        tree = self.make_tree()
        self.client.force_login(self.other)
        self.client.post(reverse('add_measurement', args=[tree.tree_id]),
                         {'measured_on': timezone.localdate().isoformat(), 'dbh_cm': '18.5'})
        self.assertEqual(tree.measurements.count(), 0)

    def test_staff_can_add_measurement(self):
        tree = self.make_tree()
        self.client.force_login(self.staff)
        self.client.post(reverse('add_measurement', args=[tree.tree_id]),
                         {'measured_on': timezone.localdate().isoformat(), 'dbh_cm': '18.5'})
        self.assertEqual(tree.measurements.count(), 1)

    def test_invalid_measurement_is_rejected(self):
        tree = self.make_tree()
        self.client.force_login(self.user)
        self.client.post(reverse('add_measurement', args=[tree.tree_id]),
                         {'measured_on': timezone.localdate().isoformat(), 'dbh_cm': '-4'})
        self.assertEqual(tree.measurements.count(), 0)

    def test_measurement_changes_the_cached_scorecard(self):
        tree = self.make_tree()
        before = self.client.get(reverse('carbon_score')).content
        Measurement.objects.create(tree=tree, dbh_cm=40, height_m=25)
        after = self.client.get(reverse('carbon_score')).content
        self.assertNotEqual(before, after)


class DataEndpointTests(BaseCase):

    def test_api_returns_geojson_without_names(self):
        self.make_tree()
        data = self.client.get(reverse('tree_data_api')).json()
        self.assertEqual(data['type'], 'FeatureCollection')
        self.assertEqual(len(data['features']), 1)
        self.assertNotIn('Wanjiku', json.dumps(data))

    def test_api_gives_every_tree_in_a_plot_the_same_key(self):
        self.make_tree()
        self.make_tree(latitude='-0.303140')                                   # same plot, same contributor
        self.make_tree(latitude='-0.304000', plot_name='Block B')              # a different plot
        features = self.client.get(reverse('tree_data_api')).json()['features']
        keys = [f['properties']['plot_key'] for f in features]
        self.assertEqual(len(features), 3)
        self.assertEqual(len(set(keys)), 2)
        self.assertEqual({f['properties']['plot'] for f in features}, {'Block A', 'Block B'})

    def test_same_plot_name_from_different_contributors_is_kept_apart(self):
        self.make_tree()
        self.make_tree(latitude='-0.304000', contributor_name='Someone Else')
        keys = {f['properties']['plot_key'] for f in self.client.get(reverse('tree_data_api')).json()['features']}
        self.assertEqual(len(keys), 2)

    def test_plot_key_does_not_reveal_the_contributor(self):
        self.make_tree()
        text = json.dumps(self.client.get(reverse('tree_data_api')).json())
        self.assertNotIn('Wanjiku', text)
        self.assertNotIn('wanjiku', text)

    def test_csv_export_needs_staff(self):
        self.assertEqual(self.client.get(reverse('export_trees_csv')).status_code, 302)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('export_trees_csv')).status_code, 302)

    def test_csv_export_for_staff(self):
        self.make_tree()
        self.client.force_login(self.staff)
        response = self.client.get(reverse('export_trees_csv'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv')
        self.assertIn('TREE-', response.content.decode())

    def test_csv_export_blocks_formula_injection(self):
        self.make_tree(contributor_name='=HYPERLINK("http://bad")')
        self.client.force_login(self.staff)
        content = self.client.get(reverse('export_trees_csv')).content.decode()
        self.assertNotIn(',=HYPERLINK', content)


class AccountTests(BaseCase):

    def test_signup_creates_user_and_logs_in(self):
        response = self.client.post(reverse('signup'), {
            'first_name': 'Grace', 'last_name': 'Chebet', 'username': 'grace',
            'email': 'grace@example.org', 'password1': 'a-Strong-pass-77', 'password2': 'a-Strong-pass-77'})
        self.assertRedirects(response, reverse('tree_registration'))
        self.assertTrue(User.objects.filter(username='grace').exists())
        self.assertEqual(int(self.client.session['_auth_user_id']), User.objects.get(username='grace').pk)

    def test_duplicate_email_is_rejected(self):
        User.objects.create_user('first', email='dup@example.org', password='pass-12345')
        response = self.client.post(reverse('signup'), {
            'first_name': 'A', 'last_name': 'B', 'username': 'second',
            'email': 'DUP@example.org', 'password1': 'a-Strong-pass-77', 'password2': 'a-Strong-pass-77'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='second').exists())

    def test_logout_requires_post(self):
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.client.post(reverse('logout'))
        self.assertNotIn('_auth_user_id', self.client.session)


class AdminTests(BaseCase):

    def test_admin_pages_load(self):
        self.make_tree()
        self.client.force_login(self.staff)
        for name in ('admin:momanyi_tree_changelist', 'admin:momanyi_treespecies_changelist',
                     'admin:momanyi_county_changelist', 'admin:momanyi_subcounty_changelist',
                     'admin:momanyi_measurement_changelist'):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_verify_action(self):
        tree = self.make_tree()
        self.client.force_login(self.staff)
        self.client.post(reverse('admin:momanyi_tree_changelist'),
                         {'action': 'mark_verified', '_selected_action': [tree.pk]})
        tree.refresh_from_db()
        self.assertEqual(tree.verification_status, 'verified')
        self.assertEqual(tree.verified_by, self.staff)
        self.assertTrue(TreeEvent.objects.filter(tree=tree, event_type='verified').exists())

    def test_rejected_trees_leave_the_scores(self):
        tree = self.make_tree()
        tree.verification_status = 'rejected'
        tree.save()
        response = self.client.get(reverse('carbon_score'))
        self.assertContains(response, 'No trees match')


class SpeciesSearchTests(BaseCase):

    def setUp(self):
        super().setUp()
        TreeSpecies.objects.create(name='Mukau', scientific_name='Melia volkensii')
        TreeSpecies.objects.create(name='Neem', scientific_name='Azadirachta indica')

    def labels(self, text):
        data = self.client.get(reverse('species_search'), {'q': text}).json()
        return [r['label'] for r in data['results']]

    def test_search_by_common_name(self):
        self.assertEqual(self.labels('muk'), ['Mukau (Melia volkensii)'])

    def test_search_by_scientific_name(self):
        self.assertEqual(self.labels('azadir'), ['Neem (Azadirachta indica)'])

    def test_names_starting_with_the_text_come_first(self):
        TreeSpecies.objects.create(name='Blue gum', scientific_name='Eucalyptus grandis')
        TreeSpecies.objects.create(name='Grandis hybrid')
        self.assertEqual(self.labels('grand')[0], 'Grandis hybrid')

    def test_short_text_returns_nothing(self):
        self.assertEqual(self.labels('m'), [])

    def test_results_are_limited(self):
        for i in range(30):
            TreeSpecies.objects.create(name=f'Acacia {i:02d}')
        self.assertEqual(len(self.labels('acacia')), 8)

    def test_registration_page_no_longer_lists_every_species(self):
        TreeSpecies.objects.create(name='Unlisted species name')
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse('tree_registration')), 'Unlisted species name')

    def test_failed_form_keeps_the_typed_species(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('tree_registration'), self.payload(plot_name=''))
        self.assertContains(response, 'value="Grevillea"')


class TypedSpeciesTests(BaseCase):
    """The species is typed as free text. It is matched to a known species, or a new one is created."""

    def register(self, **overrides):
        self.client.force_login(self.user)
        return self.client.post(reverse('tree_registration'), self.payload(**overrides))

    def test_known_name_is_matched_ignoring_capitals_and_spaces(self):
        self.register(species_name='  grevillea ')
        self.assertEqual(Tree.objects.get().species, self.species)
        self.assertEqual(TreeSpecies.objects.count(), 1)

    def test_scientific_name_matches_too(self):
        self.species.scientific_name = 'Grevillea robusta'
        self.species.save()
        self.register(species_name='GREVILLEA ROBUSTA')
        self.assertEqual(Tree.objects.get().species, self.species)

    def test_suggestion_label_is_understood(self):
        mukau = TreeSpecies.objects.create(name='Mukau', scientific_name='Melia volkensii')
        self.register(species_name='Mukau (Melia volkensii)')
        self.assertEqual(Tree.objects.get().species, mukau)

    def test_unknown_name_creates_a_species_flagged_for_review(self):
        self.register(species_name='kei apple')
        species = Tree.objects.get().species
        self.assertEqual(species.name, 'Kei apple')
        self.assertTrue(species.needs_review)
        self.assertIsNone(species.wood_density)

    def test_second_person_typing_the_same_new_name_reuses_it(self):
        self.register(species_name='Kei apple')
        self.register(species_name='KEI APPLE', latitude='-0.304000')
        self.assertEqual(TreeSpecies.objects.filter(name__iexact='kei apple').count(), 1)

    def test_blank_or_junk_names_are_rejected(self):
        for bad in ('', ' ', 'x', '1234', '!!'):
            with self.subTest(name=bad):
                self.register(species_name=bad)
        self.assertEqual(Tree.objects.count(), 0)
        self.assertEqual(TreeSpecies.objects.count(), 1)

    def test_overlong_name_is_rejected(self):
        self.register(species_name='a' * 101)
        self.assertEqual(Tree.objects.count(), 0)

    def test_failed_registration_does_not_leave_a_new_species_behind(self):
        self.register(species_name='Brand new species', subcounty=self.other_sub.pk)
        self.assertEqual(Tree.objects.count(), 0)
        self.assertFalse(TreeSpecies.objects.filter(name='Brand new species').exists())

    def test_new_species_uses_the_default_density_and_is_flagged_on_the_page(self):
        self.register(species_name='Kei apple')
        response = self.client.get(reverse('carbon_score'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'default wood density')


class SimilarSpeciesTests(BaseCase):
    """Suggestions tolerate spelling mistakes, and near-duplicates are caught before they are created."""

    def register(self, **overrides):
        self.client.force_login(self.user)
        return self.client.post(reverse('tree_registration'), self.payload(**overrides))

    def test_suggestions_find_a_misspelt_name(self):
        data = self.client.get(reverse('species_search'), {'q': 'gravil'}).json()
        self.assertEqual(data['results'][0]['label'], 'Grevillea')
        self.assertTrue(data['results'][0]['similar'])

    def test_a_close_misspelling_is_not_created_silently(self):
        response = self.register(species_name='Gravillea')
        self.assertEqual(Tree.objects.count(), 0)
        self.assertEqual(TreeSpecies.objects.count(), 1)
        self.assertContains(response, 'Did you mean')
        self.assertContains(response, 'data-fill="Grevillea"')

    def test_confirming_creates_the_new_species(self):
        self.register(species_name='Gravillea', confirm_new_species='1')
        self.assertEqual(Tree.objects.count(), 1)
        self.assertTrue(TreeSpecies.objects.get(name='Gravillea').needs_review)

    def test_a_different_species_in_the_same_genus_is_not_questioned(self):
        TreeSpecies.objects.create(name='Acacia xanthophloea')
        self.register(species_name='Acacia tortilis')
        self.assertEqual(Tree.objects.count(), 1)
        self.assertTrue(TreeSpecies.objects.filter(name='Acacia tortilis').exists())

    def test_choosing_the_suggestion_uses_the_existing_species(self):
        self.register(species_name='Grevillea')
        self.assertEqual(TreeSpecies.objects.count(), 1)
        self.assertEqual(Tree.objects.get().species, self.species)


class GpsLockTests(BaseCase):
    """Locations must come from a GPS capture. Typed or edited coordinates are refused."""

    def register(self, **overrides):
        self.client.force_login(self.user)
        return self.client.post(reverse('tree_registration'), self.payload(**overrides))

    def endpoint(self, **kwargs):
        self.client.force_login(self.user)
        return self.client.post(
            reverse('check_coordinate_availability'), data=json.dumps(kwargs),
            content_type='application/json').json()

    # -- the capture check ---------------------------------------------------
    def test_good_reading_is_accepted_and_gets_a_token(self):
        data = self.endpoint(latitude='-0.3031', longitude='36.08', accuracy=8, age_seconds=3)
        self.assertTrue(data['available'])
        self.assertTrue(data['token'])

    def test_rough_reading_is_refused(self):
        data = self.endpoint(latitude='-0.3031', longitude='36.08', accuracy=500, age_seconds=3)
        self.assertFalse(data['available'])
        self.assertIn('accuracy', data['message'])
        self.assertNotIn('token', data)

    def test_old_reading_is_refused(self):
        data = self.endpoint(latitude='-0.3031', longitude='36.08', accuracy=8, age_seconds=3600)
        self.assertFalse(data['available'])

    def test_reading_without_accuracy_is_refused(self):
        data = self.endpoint(latitude='-0.3031', longitude='36.08')
        self.assertFalse(data['available'])

    def test_a_taken_spot_gets_no_token(self):
        self.make_tree()
        data = self.endpoint(latitude='-0.3031', longitude='36.08', accuracy=8, age_seconds=3)
        self.assertFalse(data['available'])
        self.assertNotIn('token', data)

    # -- the registration ----------------------------------------------------
    def test_registration_without_a_token_is_refused(self):
        self.register(gps_token='')
        self.assertEqual(Tree.objects.count(), 0)

    def test_typed_coordinates_with_no_capture_are_refused(self):
        self.client.force_login(self.user)
        data = self.payload()
        del data['gps_token']
        self.client.post(reverse('tree_registration'), data)
        self.assertEqual(Tree.objects.count(), 0)

    def test_editing_the_coordinates_after_capture_is_refused(self):
        token = make_token(self.user.pk, -0.3031, 36.08, 5.0)
        self.register(gps_token=token, latitude='-1.286389', longitude='36.817223')   # far from the capture
        self.assertEqual(Tree.objects.count(), 0)

    def test_even_a_tiny_edit_is_refused(self):
        token = make_token(self.user.pk, -0.3031, 36.08, 5.0)
        self.register(gps_token=token, latitude='-0.303101')
        self.assertEqual(Tree.objects.count(), 0)

    def test_another_persons_token_is_refused(self):
        token = make_token(self.other.pk, -0.3031, 36.08, 5.0)
        self.register(gps_token=token)
        self.assertEqual(Tree.objects.count(), 0)

    def test_garbage_token_is_refused(self):
        self.register(gps_token='not-a-real-token')
        self.assertEqual(Tree.objects.count(), 0)

    @override_settings(RFMS_GPS_TOKEN_MAX_AGE_S=-1)
    def test_expired_token_is_refused(self):
        self.register()
        self.assertEqual(Tree.objects.count(), 0)

    def test_full_flow_capture_then_register_stores_the_accuracy(self):
        data = self.endpoint(latitude='-0.303100', longitude='36.080000', accuracy=7.4, age_seconds=2)
        self.client.post(reverse('tree_registration'),
                         self.payload(gps_token=data['token'], latitude='-0.303100', longitude='36.080000'))
        tree = Tree.objects.get()
        self.assertEqual(tree.gps_accuracy_m, 7.4)
        self.assertEqual(str(tree.latitude), '-0.30310000')

    @override_settings(RFMS_REQUIRE_GPS_CAPTURE=False)
    def test_the_rule_can_be_switched_off_for_imports_and_tests(self):
        self.client.force_login(self.user)
        data = self.payload()
        del data['gps_token']
        self.client.post(reverse('tree_registration'), data)
        self.assertEqual(Tree.objects.count(), 1)
        self.assertIsNone(Tree.objects.get().gps_accuracy_m)

    # -- the page ------------------------------------------------------------
    def test_page_offers_only_gps_capture(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('tree_registration'))
        self.assertContains(response, 'capture-gps-btn')
        for removed in ('manual-latitude', 'manual-longitude', 'search-btn', 'method-manual'):
            self.assertNotContains(response, removed)

    def test_coordinate_fields_are_read_only(self):
        self.client.force_login(self.user)
        html = self.client.get(reverse('tree_registration')).content.decode()
        for field in ('id="latitude"', 'id="longitude"'):
            start = html.index(field)
            self.assertIn('readonly', html[start:html.index('>', start)])
