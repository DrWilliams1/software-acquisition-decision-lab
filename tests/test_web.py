"""In-process HTTP checks with synthetic inputs, not observed business data."""
from copy import deepcopy
import csv
import io
import json
import unittest

from werkzeug.datastructures import MultiDict

from app import create_app
from core import calculate, sensitivity, validate_scenario
from test_core import fixture_data, fixture_scenario


class WebBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture_data()
        self.scenario = fixture_scenario()
        self.app = create_app({'TESTING': True, 'DATA': self.data,
                               'SCENARIO': self.scenario})
        self.client = self.app.test_client()

    def test_readonly_pages_and_calculation_form_render(self):
        for route in ['/', '/benchmarks', '/sources', '/method']:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)
                self.assertIn('text/html', response.content_type)
        response = self.client.post('/calculate', data=self.scenario)
        self.assertEqual(response.status_code, 200)
        self.assertIn('$439.00', response.get_data(as_text=True))
        self.assertIn('$379.60', response.get_data(as_text=True))

    def test_json_export_preserves_inputs_sources_and_exact_core_results(self):
        response = self.client.post('/export.json', data=self.scenario)
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment;', response.headers['Content-Disposition'])
        self.assertEqual(response.mimetype, 'application/json')
        payload = response.get_json()
        expected = calculate(self.scenario, self.data)
        expected['sensitivity'] = sensitivity(self.scenario, self.data)
        self.assertEqual(payload, expected)
        self.assertEqual(payload['scenario'], validate_scenario(self.scenario))
        self.assertEqual(payload['wage_basis']['developer']['source_url'],
                         'https://example.invalid/wage-fixture')
        json.dumps(payload, allow_nan=False)

    def test_csv_contains_every_year_and_same_components_as_json_export(self):
        payload = self.client.post('/export.json', data=self.scenario).get_json()
        response = self.client.post('/export.csv', data=self.scenario)
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment;', response.headers['Content-Disposition'])
        self.assertEqual(response.mimetype, 'text/csv')
        rows = list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))
        self.assertEqual(len(rows), 4)
        for option in payload['options']:
            exported = [row for row in rows if row['option'] == option['label']]
            self.assertEqual(len(exported), 2)
            for row, expected in zip(exported, option['annual_rows']):
                self.assertEqual(row['scenario'], payload['scenario']['name'])
                self.assertEqual(row['available'], 'True')
                for field in ['year', 'upfront', 'labor', 'hosting_or_integration',
                              'subscription', 'total', 'cumulative']:
                    self.assertEqual(row[field], str(expected[field]))

    def test_unavailable_plan_exports_blank_money_instead_of_zero_cost(self):
        self.scenario['users'] = 6
        payload = self.client.post('/export.json', data=self.scenario).get_json()
        unavailable = next(option for option in payload['options'] if not option['available'])
        self.assertIsNone(unavailable['total_cost'])
        self.assertTrue(unavailable['reason'])
        response = self.client.post('/export.csv', data=self.scenario)
        rows = list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))
        self.assertEqual(len(rows), 3)
        row = next(row for row in rows if row['available'] == 'False')
        self.assertTrue(row['reason'])
        for field in ['year', 'upfront', 'labor', 'hosting_or_integration',
                      'subscription', 'total', 'cumulative']:
            self.assertEqual(row[field], '')
        page = self.client.post('/calculate', data=self.scenario)
        self.assertEqual(page.status_code, 200)
        self.assertIn('Unavailable', page.get_data(as_text=True))

    def test_calculated_scenario_does_not_mutate_default_scenario_or_source_data(self):
        original_scenario = deepcopy(self.scenario)
        original_data = deepcopy(self.data)
        changed = {**self.scenario, 'name': 'Alternative planning case', 'developer_hours': '6'}
        response = self.client.post('/calculate', data=changed)
        self.assertEqual(response.status_code, 200)
        self.assertIn('$521.50', response.get_data(as_text=True))
        self.assertIn('Alternative planning case', response.get_data(as_text=True))
        home = self.client.get('/').get_data(as_text=True)
        self.assertIn('$439.00', home)
        self.assertNotIn('Alternative planning case', home)
        self.assertEqual(self.scenario, original_scenario)
        self.assertEqual(self.data, original_data)

    def test_missing_unknown_and_nonfinite_form_values_are_rejected(self):
        missing = self.scenario.copy()
        del missing['buy_annual_admin_hours']
        unknown = {**self.scenario, 'unverified_discount': '999'}
        nonfinite = {**self.scenario, 'developer_hours': 'NaN'}
        negative = {**self.scenario, 'build_annual_hosting': '-1'}
        for scenario in [missing, unknown, nonfinite, negative]:
            for route in ['/calculate', '/export.csv', '/export.json']:
                with self.subTest(route=route, keys=scenario.keys()):
                    response = self.client.post(route, data=scenario)
                    self.assertEqual(response.status_code, 400)
                    self.assertNotIn('Traceback', response.get_data(as_text=True))
                    if route == '/export.json':
                        self.assertTrue(response.get_json()['error'])

    def test_repeated_keys_and_query_string_scenarios_are_rejected(self):
        repeated = MultiDict(list(self.scenario.items()) + [('developer_hours', '999')])
        for route in ['/calculate', '/export.json', '/export.csv']:
            with self.subTest(route=route):
                self.assertEqual(self.client.post(route, data=repeated).status_code, 400)
                self.assertEqual(self.client.post(route + '?years=10',
                                                  data=self.scenario).status_code, 400)
        self.assertEqual(self.client.get('/?years=10').status_code, 400)

    def test_json_and_plain_text_bodies_cannot_bypass_form_validation(self):
        for route in ['/calculate', '/export.json', '/export.csv']:
            with self.subTest(route=route):
                self.assertEqual(self.client.post(route, json=self.scenario).status_code, 400)
                self.assertEqual(self.client.post(route, data='years=2',
                                                  content_type='text/plain').status_code, 400)

    def test_html_escapes_scenario_names_and_source_titles(self):
        self.data['roles']['developer']['occupation_title'] = '<script>bad_source()</script>'
        scenario = {**self.scenario, 'name': '<img src=x onerror=bad_scenario()>'}
        response = self.client.post('/calculate', data=scenario)
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertNotIn('<img src=x onerror=bad_scenario()>', html)
        self.assertIn('&lt;img src=x onerror=bad_scenario()&gt;', html)
        response = self.client.get('/benchmarks')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertNotIn('<script>bad_source()</script>', html)
        self.assertIn('&lt;script&gt;bad_source()&lt;/script&gt;', html)

    def test_csv_neutralizes_formula_prefixes_in_scenario_names(self):
        for name in ['=2+3', '+SUM(1,2)', '-1+1', '@SUM(1,2)', '  =2+3']:
            response = self.client.post('/export.csv', data={**self.scenario, 'name': name})
            with self.subTest(name=name):
                self.assertEqual(response.status_code, 200)
                rows = list(csv.DictReader(io.StringIO(response.get_data(as_text=True))))
                self.assertTrue(all(row['scenario'].startswith("'") for row in rows))

    def test_benchmark_search_is_literal_and_empty_search_results_are_valid(self):
        response = self.client.get('/benchmarks?q=developer')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Synthetic developer', response.get_data(as_text=True))
        self.assertNotIn('Synthetic analyst', response.get_data(as_text=True))
        for query in ["' OR 1=1 --", '%', 'no-matching-occupation']:
            with self.subTest(query=query):
                response = self.client.get('/benchmarks', query_string={'q': query})
                self.assertEqual(response.status_code, 200)
                self.assertNotIn('Synthetic developer', response.get_data(as_text=True))

    def test_benchmark_pagination_and_invalid_arguments_are_handled(self):
        for i in range(55):
            self.data['wages'].append({
                'occupation_code': f'99-{i:04}', 'occupation_title': f'Extra fixture {i:02}',
                'median_hourly': '1', 'reference_period': 'Fixture period',
                'geography': 'Synthetic geography', 'source_url': 'https://example.invalid/',
            })
        page_one = self.client.get('/benchmarks').get_data(as_text=True)
        page_two = self.client.get('/benchmarks?page=2').get_data(as_text=True)
        self.assertIn('Extra fixture 00', page_one)
        self.assertNotIn('Extra fixture 54', page_one)
        self.assertIn('Extra fixture 54', page_two)
        self.assertNotIn('Extra fixture 00', page_two)
        self.assertEqual(self.client.get('/benchmarks?page=99999').status_code, 200)
        for query in ['page=0', 'page=-1', 'page=2.5', 'page=1&page=2',
                      'unknown=1', 'q=a&q=b', 'q=' + 'x' * 101]:
            with self.subTest(query=query):
                self.assertEqual(self.client.get('/benchmarks?' + query).status_code, 400)

    def test_missing_benchmark_wage_is_not_displayed_as_zero(self):
        self.data['wages'].append({
            'occupation_code': '99-9999', 'occupation_title': 'Suppressed fixture occupation',
            'median_hourly': '', 'reference_period': 'Fixture period',
            'geography': 'Synthetic geography', 'source_url': 'https://example.invalid/',
        })
        response = self.client.get('/benchmarks?q=Suppressed')
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('Suppressed fixture occupation', html)
        self.assertNotIn('$0.00', html)

    def test_http_methods_and_unknown_routes_have_expected_status(self):
        for route in ['/calculate', '/export.json', '/export.csv']:
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 405)
        self.assertEqual(self.client.post('/benchmarks', data=self.scenario).status_code, 405)
        self.assertEqual(self.client.get('/not-a-route').status_code, 404)

    def test_untrusted_hosts_are_rejected_and_responses_have_security_headers(self):
        response = self.client.get('/', base_url='http://untrusted.example')
        self.assertEqual(response.status_code, 400)
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn("script-src 'none'", response.headers['Content-Security-Policy'])
        self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_oversized_form_body_is_rejected_without_processing(self):
        response = self.client.post('/calculate', data={**self.scenario, 'name': 'x' * 40000})
        self.assertEqual(response.status_code, 413)
        self.assertNotIn('Traceback', response.get_data(as_text=True))


if __name__ == '__main__':
    unittest.main()
