"""Behavioral tests with synthetic fixtures; no fixture is portfolio evidence."""
from copy import deepcopy
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from core import ValidationError, calculate, load_data, sensitivity, validate_scenario


def fixture_scenario():
    """Small inputs chosen for hand-verifiable component arithmetic."""
    return {
        'name': 'Synthetic arithmetic fixture', 'years': 2, 'users': 3,
        'appointments_per_month': 75, 'billing': 'annual',
        'analyst_hours': '2', 'developer_hours': '3', 'tester_hours': '4',
        'support_hours': '5', 'overhead_pct': '25', 'contingency_pct': '10',
        'build_tools_upfront': '10', 'build_migration_upfront': '40',
        'build_annual_hosting': '30', 'build_annual_maintenance_hours': '2',
        'build_annual_support_hours': '5', 'buy_setup_hours': '3',
        'buy_training_hours': '5', 'buy_migration_upfront': '7.50',
        'buy_annual_admin_hours': '2', 'buy_annual_integration_cost': '12',
        'labor_growth_pct': '10', 'subscription_growth_pct': '20',
        'other_growth_pct': '5',
    }


def fixture_data():
    roles = {}
    for role, code, rate in [
        ('analyst', '15-1211', '10'), ('developer', '15-1252', '20'),
        ('tester', '15-1253', '5'), ('support', '15-1232', '4'),
    ]:
        roles[role] = {
            'occupation_code': code, 'occupation_title': 'Synthetic ' + role,
            'median_hourly': rate, 'reference_period': 'Fixture period',
            'geography': 'Synthetic geography',
            'source_url': 'https://example.invalid/wage-fixture',
        }
    return {
        'wages': list(roles.values()), 'roles': roles,
        'plans': [{
            'id': 'fixture-tiered', 'vendor': 'Synthetic vendor',
            'plan': 'Fixture tiered plan', 'currency': 'USD', 'user_limit': 5,
            'capacity_kind': 'appointments',
            'tiers': [
                {'max_appointments': 50, 'monthly_usd': '10', 'annual_usd': '100'},
                {'max_appointments': 100, 'monthly_usd': '15', 'annual_usd': '120'},
                {'max_appointments': 200, 'monthly_usd': '18', 'annual_usd': '180'},
            ],
            'source_url': 'https://example.invalid/pricing-fixture',
            'verified_date': '2000-01-01', 'notes': ['Synthetic test data only.'],
        }],
        'provenance': {'wages': {}, 'prices': {}}, 'source_hashes': {},
    }


def zero_cost_scenario(**updates):
    scenario = fixture_scenario()
    for name in scenario:
        if name not in {'name', 'years', 'users', 'appointments_per_month', 'billing'}:
            scenario[name] = '0'
    scenario.update(updates)
    return scenario


def by_id(result, option_id):
    return next(option for option in result['options'] if option['id'] == option_id)


class ScenarioValidationTests(unittest.TestCase):
    def test_valid_numeric_inputs_are_canonical_and_json_serializable(self):
        scenario = fixture_scenario()
        scenario.update(years='2', users='3', analyst_hours=Decimal('2.00'))
        validated = validate_scenario(scenario)
        self.assertEqual(validated['years'], 2)
        self.assertEqual(validated['users'], 3)
        self.assertIsInstance(validated['analyst_hours'], str)
        self.assertEqual(Decimal(validated['analyst_hours']), Decimal('2'))
        json.dumps(validated, allow_nan=False)

    def test_missing_and_unknown_fields_are_rejected(self):
        missing = fixture_scenario()
        del missing['build_annual_hosting']
        unknown = fixture_scenario()
        unknown['guaranteed_savings'] = '1000'
        for scenario in [missing, unknown]:
            with self.subTest(fields=scenario.keys()), self.assertRaises(ValidationError):
                validate_scenario(scenario)

    def test_negative_nonfinite_blank_and_malformed_amounts_are_rejected(self):
        for value in ['-1', 'NaN', 'Infinity', '-Infinity', '', '1,000', '$100', 'abc']:
            scenario = fixture_scenario()
            scenario['developer_hours'] = value
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_scenario(scenario)

    def test_boolean_and_float_numeric_inputs_are_rejected(self):
        for field, value in [('years', True), ('users', False),
                             ('appointments_per_month', True),
                             ('developer_hours', True), ('developer_hours', 0.1)]:
            scenario = fixture_scenario()
            scenario[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                validate_scenario(scenario)

    def test_integer_fields_require_valid_whole_numbers_in_range(self):
        bad_values = {
            'years': [0, 11, '2.5', '-1'],
            'users': [0, 501, '2.5'],
            'appointments_per_month': [0, 50001, '75.5'],
        }
        for field, values in bad_values.items():
            for value in values:
                scenario = fixture_scenario()
                scenario[field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                    validate_scenario(scenario)

    def test_amount_and_percentage_upper_bounds_are_enforced(self):
        for field, value in [('developer_hours', '100000.01'),
                             ('build_tools_upfront', '10000000.01'),
                             ('overhead_pct', '100.01'), ('contingency_pct', '100.01'),
                             ('labor_growth_pct', '30.01'),
                             ('subscription_growth_pct', '30.01'),
                             ('other_growth_pct', '30.01')]:
            scenario = fixture_scenario()
            scenario[field] = value
            with self.subTest(field=field), self.assertRaises(ValidationError):
                validate_scenario(scenario)

    def test_billing_and_name_types_are_validated(self):
        for field, value in [('billing', 'weekly'), ('billing', 'ANNUAL'),
                             ('name', 'x' * 81), ('name', None), ('name', 7)]:
            scenario = fixture_scenario()
            scenario[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                validate_scenario(scenario)


class CostCalculationTests(unittest.TestCase):
    def setUp(self):
        self.scenario = fixture_scenario()
        self.data = fixture_data()

    def test_first_year_includes_implementation_and_recurring_costs_for_both_options(self):
        result = calculate(self.scenario, self.data)
        custom = by_id(result, 'custom')
        buy = by_id(result, 'fixture-tiered')
        # Build labor: 2*10 + 3*20 + 4*5 + 5*4 = 120.
        # Loaded labor 150; tools+migration50; 10% contingency =>220.
        # Year-one maintenance/support: (2*20+5*4)*1.25=75, hosting30.
        self.assertEqual(custom['upfront_total'], '220.00')
        self.assertEqual(custom['annual_rows'][0], {
            'year': 1, 'upfront': '220.00', 'labor': '75.00',
            'hosting_or_integration': '30.00', 'subscription': '0.00',
            'total': '325.00', 'cumulative': '325.00',
        })
        # Buy: (3*10+5*4)*1.25+7.50=70 upfront; 10+12+120 ongoing.
        self.assertEqual(buy['upfront_total'], '70.00')
        self.assertEqual(buy['annual_rows'][0], {
            'year': 1, 'upfront': '70.00', 'labor': '10.00',
            'hosting_or_integration': '12.00', 'subscription': '120.00',
            'total': '212.00', 'cumulative': '212.00',
        })

    def test_each_growth_rate_applies_to_its_own_recurring_costs_from_year_two(self):
        result = calculate(self.scenario, self.data)
        custom = by_id(result, 'custom')
        buy = by_id(result, 'fixture-tiered')
        self.assertEqual(custom['annual_rows'][1], {
            'year': 2, 'upfront': '0.00', 'labor': '82.50',
            'hosting_or_integration': '31.50', 'subscription': '0.00',
            'total': '114.00', 'cumulative': '439.00',
        })
        self.assertEqual(buy['annual_rows'][1], {
            'year': 2, 'upfront': '0.00', 'labor': '11.00',
            'hosting_or_integration': '12.60', 'subscription': '144.00',
            'total': '167.60', 'cumulative': '379.60',
        })
        self.assertEqual(custom['total_cost'], '439.00')
        self.assertEqual(buy['total_cost'], '379.60')

    def test_zero_growth_reconciles_with_upfront_plus_years_times_recurring(self):
        self.scenario.update(years=3, labor_growth_pct='0', subscription_growth_pct='0',
                             other_growth_pct='0')
        result = calculate(self.scenario, self.data)
        self.assertEqual(by_id(result, 'custom')['total_cost'], '535.00')  # 220+3*105
        self.assertEqual(by_id(result, 'fixture-tiered')['total_cost'], '496.00')  # 70+3*142

    def test_monthly_billing_uses_twelve_months_and_not_the_annual_commitment_price(self):
        self.scenario['billing'] = 'monthly'
        buy = by_id(calculate(self.scenario, self.data), 'fixture-tiered')
        self.assertEqual(buy['annual_rows'][0]['subscription'], '180.00')
        self.assertEqual(buy['annual_rows'][1]['subscription'], '216.00')
        self.assertEqual(buy['total_cost'], '511.60')

    def test_contingency_is_applied_once_to_build_upfront_only(self):
        baseline = calculate(self.scenario, self.data)
        self.scenario['contingency_pct'] = '0'
        no_contingency = calculate(self.scenario, self.data)
        self.assertEqual(by_id(no_contingency, 'custom')['upfront_total'], '200.00')
        self.assertEqual(by_id(no_contingency, 'custom')['total_cost'], '419.00')
        self.assertEqual(by_id(no_contingency, 'fixture-tiered'),
                         by_id(baseline, 'fixture-tiered'))

    def test_money_rounds_half_up_and_totals_sum_the_displayed_components(self):
        self.data['roles']['developer']['median_hourly'] = '0.05'
        scenario = zero_cost_scenario(developer_hours='0.1',
                                      build_annual_maintenance_hours='0.1')
        custom = by_id(calculate(scenario, self.data), 'custom')
        self.assertEqual(custom['upfront_total'], '0.01')
        self.assertEqual(custom['annual_rows'][0]['labor'], '0.01')
        self.assertEqual(custom['annual_rows'][0]['total'], '0.02')
        self.assertEqual(custom['total_cost'], '0.03')
        for option in calculate(self.scenario, self.data)['options']:
            cumulative = Decimal('0')
            for row in option['annual_rows']:
                expected = sum(Decimal(row[field]) for field in
                               ['upfront', 'labor', 'hosting_or_integration', 'subscription'])
                self.assertEqual(Decimal(row['total']), expected)
                cumulative += expected
                self.assertEqual(Decimal(row['cumulative']), cumulative)
            self.assertEqual(Decimal(option['total_cost']), cumulative)

    def test_zero_assumed_build_costs_remain_zero_without_invented_fees(self):
        custom = by_id(calculate(zero_cost_scenario(), self.data), 'custom')
        self.assertEqual(custom['upfront_total'], '0.00')
        self.assertEqual(custom['total_cost'], '0.00')

    def test_calculation_preserves_inputs_and_retains_wage_source_identity(self):
        original_scenario = deepcopy(self.scenario)
        original_data = deepcopy(self.data)
        result = calculate(self.scenario, self.data)
        self.assertEqual(self.scenario, original_scenario)
        self.assertEqual(self.data, original_data)
        self.assertEqual(result['wage_basis']['developer']['reference_period'], 'Fixture period')
        self.assertEqual(result['wage_basis']['developer']['source_url'],
                         'https://example.invalid/wage-fixture')
        json.dumps(result, allow_nan=False)

    def test_calculate_cannot_bypass_scenario_validation(self):
        self.scenario['developer_hours'] = '-1'
        with self.assertRaises(ValidationError):
            calculate(self.scenario, self.data)


class SubscriptionCapacityTests(unittest.TestCase):
    def setUp(self):
        self.scenario = fixture_scenario()
        self.data = fixture_data()

    def test_smallest_sufficient_tier_includes_exact_capacity_boundaries(self):
        for volume, price in [(1, '100.00'), (50, '100.00'), (51, '120.00'),
                              (100, '120.00'), (101, '180.00'), (200, '180.00')]:
            self.scenario['appointments_per_month'] = volume
            option = by_id(calculate(self.scenario, self.data), 'fixture-tiered')
            with self.subTest(volume=volume):
                self.assertTrue(option['available'])
                self.assertEqual(option['annual_rows'][0]['subscription'], price)

    def test_above_largest_documented_tier_is_unavailable_without_extrapolation(self):
        self.scenario['appointments_per_month'] = 201
        option = by_id(calculate(self.scenario, self.data), 'fixture-tiered')
        self.assertFalse(option['available'])
        self.assertIsNone(option['total_cost'])
        self.assertEqual(option['annual_rows'], [])
        self.assertTrue(option['reason'])

    def test_user_limit_is_inclusive_and_excess_users_do_not_get_fictitious_seats(self):
        self.scenario['users'] = 5
        self.assertTrue(by_id(calculate(self.scenario, self.data), 'fixture-tiered')['available'])
        self.scenario['users'] = 6
        option = by_id(calculate(self.scenario, self.data), 'fixture-tiered')
        self.assertFalse(option['available'])
        self.assertIsNone(option['total_cost'])

    def test_unknown_user_capacity_is_not_treated_as_unlimited(self):
        self.data['plans'][0]['user_limit'] = None
        option = by_id(calculate(self.scenario, self.data), 'fixture-tiered')
        self.assertFalse(option['available'])
        self.assertIsNone(option['total_cost'])
        self.assertTrue(option['reason'])

    def test_missing_selected_billing_price_is_not_zero_or_fallback_billing(self):
        self.data['plans'][0]['tiers'][1]['annual_usd'] = None
        annual = by_id(calculate(self.scenario, self.data), 'fixture-tiered')
        self.assertFalse(annual['available'])
        self.assertIsNone(annual['total_cost'])
        self.scenario['billing'] = 'monthly'
        monthly = by_id(calculate(self.scenario, self.data), 'fixture-tiered')
        self.assertTrue(monthly['available'])
        self.assertEqual(monthly['annual_rows'][0]['subscription'], '180.00')

    def test_non_volume_plan_uses_its_documented_price_without_inventing_tiers(self):
        self.data['plans'][0].update(capacity_kind='none', tiers=[
            {'max_appointments': None, 'monthly_usd': '9', 'annual_usd': '90'}])
        self.scenario['appointments_per_month'] = 50000
        option = by_id(calculate(self.scenario, self.data), 'fixture-tiered')
        self.assertTrue(option['available'])
        self.assertEqual(option['annual_rows'][0]['subscription'], '90.00')


class SensitivityTests(unittest.TestCase):
    def test_valid_fractional_hours_keep_exact_products_in_every_sensitivity_point(self):
        scenario = zero_cost_scenario(developer_hours='0.000001')
        report = sensitivity(scenario, fixture_data())
        self.assertEqual(len(report['points']), 6)
        for point in report['points']:
            self.assertEqual(Decimal(point['developer_hours']),
                             Decimal('0.000001') * Decimal(point['multiplier']))
            self.assertTrue(by_id(point, 'custom')['available'])
            self.assertTrue(by_id(point, 'fixture-tiered')['available'])
        exact_point = next(p for p in report['points'] if p['multiplier'] == '1.25')
        self.assertEqual(exact_point['developer_hours'], '0.00000125')

    def test_known_crossover_is_visible_without_changing_subscription_costs(self):
        data = fixture_data()
        data['plans'][0].update(capacity_kind='none', tiers=[
            {'max_appointments': None, 'monthly_usd': '20', 'annual_usd': '150'}])
        scenario = zero_cost_scenario(years=1, developer_hours='10')
        report = sensitivity(scenario, data)
        points = {Decimal(p['multiplier']): p for p in report['points']}
        self.assertEqual(by_id(points[Decimal('0.5')], 'custom')['total_cost'], '100.00')
        self.assertEqual(by_id(points[Decimal('0.75')], 'custom')['total_cost'], '150.00')
        self.assertEqual(by_id(points[Decimal('1')], 'custom')['total_cost'], '200.00')
        for point in report['points']:
            self.assertEqual(by_id(point, 'fixture-tiered')['total_cost'], '150.00')

    def test_sensitivity_changes_only_one_time_developer_hours(self):
        scenario = fixture_scenario()
        data = fixture_data()
        original = deepcopy(scenario)
        points = {Decimal(p['multiplier']): p for p in sensitivity(scenario, data)['points']}
        # Doubling the developer's initial 60 dollars adds 60*1.25*1.10=82.50.
        self.assertEqual(by_id(points[Decimal('2')], 'custom')['total_cost'], '521.50')
        self.assertEqual(by_id(points[Decimal('1')], 'custom')['total_cost'], '439.00')
        self.assertEqual(by_id(points[Decimal('2')], 'fixture-tiered')['total_cost'], '379.60')
        self.assertEqual(scenario, original)

    def test_out_of_range_sensitivity_points_are_explicitly_unavailable(self):
        scenario = zero_cost_scenario(developer_hours='100000')
        report = sensitivity(scenario, fixture_data())
        points = {Decimal(p['multiplier']): p for p in report['points']}
        self.assertTrue(by_id(points[Decimal('1')], 'custom')['available'])
        for multiplier in ['1.25', '1.5', '2']:
            point = points[Decimal(multiplier)]
            self.assertTrue(all(not option['available'] and option['total_cost'] is None
                                for option in point['options']))
            self.assertTrue(point.get('reason') or any(o.get('reason') for o in point['options']))


class DatasetLoadingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.data = fixture_data()
        self.write_data()

    def write_data(self):
        with (self.directory / 'wages.csv').open('w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=[
                'occupation_code', 'occupation_title', 'median_hourly',
                'reference_period', 'geography', 'source_url',
            ])
            writer.writeheader()
            writer.writerows(self.data['wages'])
        (self.directory / 'prices.json').write_text(json.dumps({
            'schema_version': 1, 'plans': self.data['plans'],
            'captured_at_utc': '2000-01-01T00:00:00Z',
        }), encoding='utf-8')
        for name in ['wage_provenance.json', 'price_provenance.json']:
            (self.directory / name).write_text('{}', encoding='utf-8')

    def test_role_lookup_uses_occupation_codes_and_retains_source_period(self):
        data = load_data(self.directory)
        self.assertEqual(data['roles']['developer']['occupation_code'], '15-1252')
        self.assertEqual(data['roles']['developer']['reference_period'], 'Fixture period')
        self.assertEqual(Decimal(data['roles']['developer']['median_hourly']), Decimal('20'))
        self.assertEqual(len(data['wages']), 4)
        self.assertTrue(data['source_hashes'])

    def test_missing_required_role_does_not_silently_use_another_wage(self):
        self.data['wages'] = [r for r in self.data['wages'] if r['occupation_code'] != '15-1252']
        self.write_data()
        with self.assertRaises(ValidationError):
            load_data(self.directory)

    def test_duplicate_occupation_identifiers_are_rejected(self):
        self.data['wages'].append(deepcopy(self.data['wages'][0]))
        self.write_data()
        with self.assertRaises(ValidationError):
            load_data(self.directory)

    def test_suppressed_nonrole_wages_are_retained_but_required_role_must_be_usable(self):
        other = deepcopy(self.data['wages'][0])
        other.update(occupation_code='99-9999', occupation_title='Suppressed fixture', median_hourly='')
        self.data['wages'].append(other)
        self.write_data()
        self.assertEqual(len(load_data(self.directory)['wages']), 5)
        self.data['wages'][0]['median_hourly'] = ''
        self.write_data()
        with self.assertRaises(ValidationError):
            load_data(self.directory)

    def test_foreign_currency_is_not_assumed_to_be_us_dollars(self):
        self.data['plans'][0]['currency'] = 'EUR'
        self.write_data()
        with self.assertRaises(ValidationError):
            load_data(self.directory)

    def test_duplicate_plan_ids_or_tier_capacities_are_rejected(self):
        self.data['plans'].append(deepcopy(self.data['plans'][0]))
        self.write_data()
        with self.assertRaises(ValidationError):
            load_data(self.directory)
        self.data = fixture_data()
        self.data['plans'][0]['tiers'].append(deepcopy(self.data['plans'][0]['tiers'][0]))
        self.write_data()
        with self.assertRaises(ValidationError):
            load_data(self.directory)

    def test_unordered_unique_tiers_still_select_the_smallest_sufficient_capacity(self):
        self.data['plans'][0]['tiers'].reverse()
        self.write_data()
        result = calculate(fixture_scenario(), load_data(self.directory))
        self.assertEqual(by_id(result, 'fixture-tiered')['annual_rows'][0]['subscription'], '120.00')

    def test_claimed_file_hash_mismatch_is_detected(self):
        expected = hashlib.sha256((self.directory / 'wages.csv').read_bytes()).hexdigest()
        (self.directory / 'wage_provenance.json').write_text(json.dumps({
            'files': {'wages.csv': {'sha256': expected}},
        }), encoding='utf-8')
        with (self.directory / 'wages.csv').open('a', encoding='utf-8') as handle:
            handle.write('\n')
        with self.assertRaises(ValidationError):
            load_data(self.directory)


if __name__ == '__main__':
    unittest.main()
