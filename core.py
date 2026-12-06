"""Exact, deterministic scenario calculations using dated source observations.

Wages and advertised subscriptions are real input observations. Hours, growth,
overhead, maintenance, and resulting ownership costs are planning assumptions
and modeled estimates. This module does not recommend or purchase software.
"""
from __future__ import annotations

from collections.abc import Mapping
import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
import hashlib
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
VERSION = '1.0'
CENT = Decimal('0.01')
ZERO = Decimal('0')
ONE = Decimal('1')
ROLE_CODES = {
    'analyst': '15-1211',
    'developer': '15-1252',
    'tester': '15-1253',
    'support': '15-1232',
}
INTEGER_LIMITS = {
    'years': (1, 10),
    'users': (1, 500),
    'appointments_per_month': (1, 50000),
}
HOUR_FIELDS = (
    'analyst_hours', 'developer_hours', 'tester_hours', 'support_hours',
    'build_annual_maintenance_hours', 'build_annual_support_hours',
    'buy_setup_hours', 'buy_training_hours', 'buy_annual_admin_hours',
)
MONEY_FIELDS = (
    'build_tools_upfront', 'build_migration_upfront', 'build_annual_hosting',
    'buy_migration_upfront', 'buy_annual_integration_cost',
)
PERCENT_FIELDS = ('overhead_pct', 'contingency_pct')
GROWTH_FIELDS = ('labor_growth_pct', 'subscription_growth_pct', 'other_growth_pct')
SCENARIO_FIELDS = (
    'name', 'years', 'users', 'appointments_per_month', 'billing',
    *HOUR_FIELDS, *MONEY_FIELDS, *PERCENT_FIELDS, *GROWTH_FIELDS,
)
WAGE_FIELDS = {
    'occupation_code', 'occupation_title', 'median_hourly',
    'reference_period', 'geography', 'source_url',
}
SCOPE_NOTE = (
    'Modeled ownership costs under the selected assumptions, not observed '
    'project costs, realized savings, vendor quotes, or a purchase recommendation.'
)


class ValidationError(ValueError):
    """An input or captured data record cannot be used without guessing."""


def _decimal(value, name, maximum=Decimal('10000000')):
    """Accept finite plain decimal input with at most six fractional places."""
    if isinstance(value, bool) or isinstance(value, float):
        raise ValidationError(f'{name} must be an exact decimal string or integer.')
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValidationError(f'{name} must be finite.')
        # Bound exponents before formatting, which could otherwise allocate a
        # very long string from an adversarial Decimal exponent.
        if value.adjusted() > 10 or value.as_tuple().exponent < -6:
            raise ValidationError(f'{name} supports at most six decimal places and the stated range.')
        value = format(value, 'f')
    elif isinstance(value, int):
        if value < 0 or value > maximum:
            raise ValidationError(f'{name} must be between 0 and {maximum}.')
        value = str(value)
    elif isinstance(value, str):
        value = value.strip()
    else:
        raise ValidationError(f'{name} must be an exact decimal string or integer.')
    if len(value) > 40 or not re.fullmatch(r'[0-9]+(?:\.[0-9]{1,6})?', value):
        raise ValidationError(f'{name} must be nonnegative, using at most six decimal places.')
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise ValidationError(f'{name} is not a decimal number.') from error
    if not number.is_finite() or number < ZERO or number > maximum:
        raise ValidationError(f'{name} must be between 0 and {maximum}.')
    return number


def _integer(value, name, minimum, maximum):
    if isinstance(value, bool):
        raise ValidationError(f'{name} must be a whole number.')
    if isinstance(value, str):
        value = value.strip()
        if len(value) > 8 or not re.fullmatch(r'[0-9]+', value):
            raise ValidationError(f'{name} must be a whole number.')
        value = int(value)
    if not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValidationError(f'{name} must be between {minimum} and {maximum}.')
    return value


def _canonical(number):
    if number == ZERO:
        return '0'
    return format(number, 'f').rstrip('0').rstrip('.') if '.' in format(number, 'f') else format(number, 'f')


def _money(number):
    return format(number.quantize(CENT, rounding=ROUND_HALF_UP), '.2f')


def _cents(number):
    return number.quantize(CENT, rounding=ROUND_HALF_UP)


def _text(value, name, maximum=300):
    if not isinstance(value, str):
        raise ValidationError(f'{name} must be text.')
    value = value.strip()
    if not value or len(value) > maximum or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValidationError(f'{name} must contain 1–{maximum} printable characters.')
    return value


def validate_scenario(mapping):
    """Reject incomplete or unknown fields and return JSON-friendly inputs."""
    if not isinstance(mapping, Mapping):
        raise ValidationError('A scenario must be an object of named inputs.')
    actual, expected = set(mapping), set(SCENARIO_FIELDS)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(str(key) for key in actual - expected)
        details = []
        if missing:
            details.append('missing: ' + ', '.join(missing))
        if unknown:
            details.append('unknown: ' + ', '.join(unknown))
        raise ValidationError('Scenario fields do not match the model (' + '; '.join(details) + ').')
    result = {'name': _text(mapping['name'], 'name', 80)}
    for name, (minimum, maximum) in INTEGER_LIMITS.items():
        result[name] = _integer(mapping[name], name, minimum, maximum)
    billing = mapping['billing']
    if billing not in ('annual', 'monthly'):
        raise ValidationError('billing must be annual or monthly.')
    result['billing'] = billing
    for names, maximum in (
        (HOUR_FIELDS, Decimal('100000')),
        (MONEY_FIELDS, Decimal('10000000')),
        (PERCENT_FIELDS, Decimal('100')),
        (GROWTH_FIELDS, Decimal('30')),
    ):
        for name in names:
            result[name] = _canonical(_decimal(mapping[name], name, maximum))
    return result


def default_scenario():
    """Read a fresh copy of the documented editable planning assumptions."""
    return validate_scenario(json.loads((ROOT / 'scenario.json').read_text(encoding='utf-8')))


def _verify_receipt_files(directory, receipt):
    files = receipt.get('files', {})
    if not isinstance(files, dict):
        raise ValidationError('Source receipt files must be an object.')
    for name, evidence in files.items():
        if not isinstance(name, str) or not isinstance(evidence, dict):
            raise ValidationError('Malformed source file evidence.')
        path = (directory / name).resolve()
        if Path(name).is_absolute() or directory.resolve() not in path.parents:
            raise ValidationError('Source receipt contains an unsafe relative file path.')
        expected = evidence.get('sha256')
        if not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{64}', expected):
            raise ValidationError(f'Source hash is missing or invalid for {name}.')
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValidationError(f'Captured source file differs from its receipt: {name}.')


def _validated_plan(plan):
    if not isinstance(plan, Mapping):
        raise ValidationError('Each subscription plan must be an object.')
    required = {'id', 'vendor', 'plan', 'currency', 'user_limit', 'capacity_kind',
                'tiers', 'source_url', 'verified_date', 'notes'}
    if not required <= set(plan):
        raise ValidationError('A subscription observation is missing required fields.')
    identifier = _text(plan['id'], 'plan id', 80)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]*', identifier) or identifier == 'custom':
        raise ValidationError('Subscription plan IDs must be simple unique identifiers other than custom.')
    if plan['currency'] != 'USD':
        raise ValidationError('Only verified USD prices are supported; no currency conversion is assumed.')
    if plan['capacity_kind'] not in ('appointments', 'none'):
        raise ValidationError('Unknown subscription capacity basis.')
    user_limit = plan['user_limit']
    if user_limit is not None:
        user_limit = _integer(user_limit, 'plan user limit', 1, 1000000)
    if not isinstance(plan['notes'], list) or any(not isinstance(note, str) for note in plan['notes']):
        raise ValidationError('Subscription notes must be a list of text strings.')
    tiers = plan['tiers']
    if not isinstance(tiers, list) or not tiers:
        raise ValidationError('A subscription observation needs at least one price tier.')
    normalized, capacities = [], set()
    for tier in tiers:
        if not isinstance(tier, Mapping) or not {'max_appointments', 'monthly_usd', 'annual_usd'} <= set(tier):
            raise ValidationError('Malformed subscription price tier.')
        capacity = tier['max_appointments']
        if plan['capacity_kind'] == 'appointments':
            capacity = _integer(capacity, 'appointment capacity', 1, 1000000)
        elif capacity is not None:
            raise ValidationError('An untiered plan must not claim an appointment capacity.')
        if capacity in capacities:
            raise ValidationError('Duplicate subscription tier capacities are ambiguous.')
        capacities.add(capacity)
        normalized_tier = {'max_appointments': capacity}
        for field in ('monthly_usd', 'annual_usd'):
            value = tier[field]
            normalized_tier[field] = None if value is None else _canonical(_decimal(value, field))
        normalized.append(normalized_tier)
    normalized.sort(key=lambda row: row['max_appointments'] or 0)
    if plan['capacity_kind'] == 'none' and len(normalized) != 1:
        raise ValidationError('An untiered plan must have exactly one price row.')
    return {**dict(plan), 'id':identifier, 'vendor':_text(plan['vendor'], 'vendor'),
            'plan':_text(plan['plan'], 'plan name'), 'user_limit':user_limit,
            'source_url':_text(plan['source_url'], 'price source URL', 2000),
            'verified_date':_text(plan['verified_date'], 'price verification date', 80),
            'tiers':normalized, 'notes':list(plan['notes'])}


def _validated_data(data):
    if not isinstance(data, Mapping) or not isinstance(data.get('roles'), Mapping):
        raise ValidationError('Role wage observations are required.')
    roles = {}
    for role, code in ROLE_CODES.items():
        row = data['roles'].get(role)
        if not isinstance(row, Mapping) or not WAGE_FIELDS <= set(row):
            raise ValidationError(f'A complete wage observation is required for {role}.')
        if row['occupation_code'] != code:
            raise ValidationError(f'The {role} observation has the wrong occupation code.')
        wage = _decimal(row['median_hourly'], role + ' hourly wage', Decimal('10000'))
        if wage <= ZERO:
            raise ValidationError(f'The {role} median wage must be available and positive.')
        roles[role] = {**dict(row), 'median_hourly':_canonical(wage)}
    reference = {(row['reference_period'], row['geography']) for row in roles.values()}
    if len(reference) != 1:
        raise ValidationError('The four role observations must share a wage period and geography.')
    if not isinstance(data.get('plans'), list):
        raise ValidationError('A list of captured subscription plans is required.')
    plans = [_validated_plan(plan) for plan in data['plans']]
    if len({plan['id'] for plan in plans}) != len(plans):
        raise ValidationError('Duplicate subscription plan identifiers are ambiguous.')
    return {**dict(data), 'roles':roles, 'plans':plans}


def load_data(data_dir=None):
    """Load captured observations, validating available receipt hashes offline."""
    directory = Path(data_dir) if data_dir is not None else ROOT / 'data'
    try:
        wage_provenance = json.loads((directory / 'wage_provenance.json').read_text(encoding='utf-8'))
        price_provenance = json.loads((directory / 'price_provenance.json').read_text(encoding='utf-8'))
        if not isinstance(wage_provenance, dict) or not isinstance(price_provenance, dict):
            raise ValidationError('Source provenance must contain JSON objects.')
        _verify_receipt_files(directory, wage_provenance)
        _verify_receipt_files(directory, price_provenance)
        with (directory / 'wages.csv').open(encoding='utf-8-sig', newline='') as handle:
            reader = csv.DictReader(handle)
            if not WAGE_FIELDS <= set(reader.fieldnames or ()):
                raise ValidationError('The wage snapshot is missing required columns.')
            wages = list(reader)
        indexed = {}
        for row in wages:
            code = row['occupation_code']
            if not re.fullmatch(r'[0-9]{2}-[0-9]{4}', code or ''):
                raise ValidationError('A wage observation has an invalid occupation code.')
            if code in indexed:
                raise ValidationError('Duplicate occupation codes make wage selection ambiguous.')
            for field in WAGE_FIELDS - {'median_hourly'}:
                _text(row[field], 'wage ' + field, 2000)
            if row['median_hourly']:
                wage = _decimal(row['median_hourly'], 'median hourly wage', Decimal('10000'))
                if wage <= ZERO:
                    raise ValidationError('Published hourly medians must be positive or blank if suppressed.')
            indexed[code] = row
        roles = {}
        for role, code in ROLE_CODES.items():
            if code not in indexed:
                raise ValidationError(f'Missing required wage role {role} ({code}).')
            roles[role] = indexed[code]
        prices = json.loads((directory / 'prices.json').read_text(encoding='utf-8'))
        if not isinstance(prices, dict) or prices.get('schema_version') != 1:
            raise ValidationError('Unsupported subscription snapshot version.')
        source_hashes = {name:hashlib.sha256((directory / name).read_bytes()).hexdigest()
                         for name in ('wages.csv', 'prices.json', 'wage_provenance.json', 'price_provenance.json')}
        return _validated_data({'wages':wages, 'roles':roles, 'plans':prices.get('plans'),
                                'provenance':{'wages':wage_provenance, 'prices':price_provenance},
                                'source_hashes':source_hashes})
    except (OSError, UnicodeError, json.JSONDecodeError, csv.Error) as error:
        raise ValidationError('The captured data files could not be read. Download the complete repository.') from error


def _unavailable(identifier, label, reason, notes=None):
    return {'id':identifier, 'label':label, 'available':False, 'reason':reason,
            'upfront_total':None, 'annual_rows':[], 'total_cost':None,
            'subscription_basis':None, 'assumptions':list(notes or [])}


def _annual_rows(years, upfront, labor_base, other_base, subscription_base,
                 labor_growth, other_growth, subscription_growth):
    rows, cumulative = [], ZERO
    for year in range(1, years + 1):
        initial = upfront if year == 1 else ZERO
        labor = _cents(labor_base * labor_growth ** (year - 1))
        other = _cents(other_base * other_growth ** (year - 1))
        subscription = _cents(subscription_base * subscription_growth ** (year - 1))
        total = initial + labor + other + subscription
        cumulative += total
        rows.append({'year':year, 'upfront':_money(initial), 'labor':_money(labor),
                     'hosting_or_integration':_money(other), 'subscription':_money(subscription),
                     'total':_money(total), 'cumulative':_money(cumulative)})
    return rows


def _subscription(plan, scenario):
    if plan['user_limit'] is None:
        return None, 'The captured source does not verify this plan’s user capacity.'
    if scenario['users'] > plan['user_limit']:
        return None, f"The scenario needs {scenario['users']} users; the captured plan includes at most {plan['user_limit']}."
    if plan['capacity_kind'] == 'appointments':
        qualifying = [tier for tier in plan['tiers'] if tier['max_appointments'] >= scenario['appointments_per_month']]
        if not qualifying:
            return None, 'The requested monthly workload exceeds all captured appointment tiers; a new quote is required.'
        tier = min(qualifying, key=lambda row:row['max_appointments'])
    else:
        tier = plan['tiers'][0]
    field = 'annual_usd' if scenario['billing'] == 'annual' else 'monthly_usd'
    if tier[field] is None:
        return None, f"The selected tier has no verified {scenario['billing']} price in this snapshot."
    price = Decimal(tier[field])
    annual_cost = price if scenario['billing'] == 'annual' else price * 12
    return {'vendor':plan['vendor'], 'plan':plan['plan'], 'billing':scenario['billing'],
            'advertised_price_usd':_money(price),
            'advertised_price_period':'year' if scenario['billing'] == 'annual' else 'month',
            'annual_subscription_usd':_money(_cents(annual_cost)),
            'user_limit':plan['user_limit'], 'capacity_kind':plan['capacity_kind'],
            'max_appointments':tier['max_appointments'], 'source_url':plan['source_url'],
            'verified_date':plan['verified_date']}, None


def calculate(scenario, data=None):
    """Calculate full-year nominal USD costs; no future-price prediction."""
    scenario = validate_scenario(scenario)
    data = load_data() if data is None else _validated_data(data)
    return _calculate_canonical(scenario, data)


def _calculate_canonical(scenario, data):
    """Internal calculation on validated inputs, including exact sensitivity products."""
    with localcontext() as context:
        context.prec = 50
        values = {name:Decimal(scenario[name]) for name in (*HOUR_FIELDS, *MONEY_FIELDS, *PERCENT_FIELDS, *GROWTH_FIELDS)}
        wages = {role:Decimal(row['median_hourly']) for role, row in data['roles'].items()}
        overhead = ONE + values['overhead_pct'] / 100
        growth = {name:ONE + values[name] / 100 for name in GROWTH_FIELDS}
        direct_labor = sum((values[role + '_hours'] * wage for role, wage in wages.items()), ZERO)
        loaded_labor = _cents(direct_labor * overhead)
        tools = _cents(values['build_tools_upfront'])
        migration = _cents(values['build_migration_upfront'])
        subtotal = loaded_labor + tools + migration
        contingency = _cents(subtotal * values['contingency_pct'] / 100)
        build_upfront = subtotal + contingency
        build_labor_base = (values['build_annual_maintenance_hours'] * wages['developer']
                            + values['build_annual_support_hours'] * wages['support']) * overhead
        rows = _annual_rows(scenario['years'], build_upfront, build_labor_base,
                            values['build_annual_hosting'], ZERO,
                            growth['labor_growth_pct'], growth['other_growth_pct'], growth['subscription_growth_pct'])
        custom = {'id':'custom', 'label':'Custom build', 'available':True, 'reason':None,
                  'upfront_total':_money(build_upfront), 'annual_rows':rows,
                  'total_cost':rows[-1]['cumulative'], 'subscription_basis':None,
                  'upfront_breakdown':{'loaded_labor':_money(loaded_labor), 'tools':_money(tools),
                                       'migration':_money(migration), 'contingency':_money(contingency)},
                  'recurring_basis':{'labor':_money(build_labor_base),
                                     'hosting_or_integration':_money(values['build_annual_hosting']),
                                     'subscription':'0.00'},
                  'assumptions':[
                      'The entered implementation hours can deliver the required scope; feasibility is not verified.',
                      'BLS wage medians are employee wages, not contractor rates or complete employer costs; the overhead input is a separate assumption.',
                      'Contingency is applied once to rounded upfront loaded labor, tools, and migration.',
                      'Maintenance, support, and hosting begin in year 1 and continue for the full horizon.',
                  ]}
        options = [custom]
        buy_loaded = _cents((values['buy_setup_hours'] * wages['analyst']
                             + values['buy_training_hours'] * wages['support']) * overhead)
        buy_migration = _cents(values['buy_migration_upfront'])
        buy_upfront = buy_loaded + buy_migration
        buy_labor_base = values['buy_annual_admin_hours'] * wages['support'] * overhead
        for plan in data['plans']:
            label = plan['vendor'] + ' ' + plan['plan']
            basis, reason = _subscription(plan, scenario)
            notes = [*plan['notes'],
                     'Advertised plan features have not been pilot-tested against the business requirements.',
                     'Setup, training, migration, integration, and administration are buyer-supplied estimates, not included vendor services.',
                     'Future subscription growth is an editable assumption, not a guaranteed renewal price.']
            if reason:
                options.append(_unavailable(plan['id'], label, reason, notes))
                continue
            rows = _annual_rows(scenario['years'], buy_upfront, buy_labor_base,
                                values['buy_annual_integration_cost'], Decimal(basis['annual_subscription_usd']),
                                growth['labor_growth_pct'], growth['other_growth_pct'], growth['subscription_growth_pct'])
            options.append({'id':plan['id'], 'label':label, 'available':True, 'reason':None,
                            'upfront_total':_money(buy_upfront), 'annual_rows':rows,
                            'total_cost':rows[-1]['cumulative'], 'subscription_basis':basis,
                            'upfront_breakdown':{'loaded_labor':_money(buy_loaded), 'migration':_money(buy_migration)},
                            'recurring_basis':{'labor':_money(buy_labor_base),
                                               'hosting_or_integration':_money(values['buy_annual_integration_cost']),
                                               'subscription':basis['annual_subscription_usd']},
                            'assumptions':notes})
        return {'model_version':VERSION, 'scenario':scenario, 'years':scenario['years'], 'currency':'USD',
                'wage_basis':{role:{'occupation_code':row['occupation_code'], 'title':row['occupation_title'],
                                    'median_hourly':_money(Decimal(row['median_hourly'])),
                                    'reference_period':row['reference_period'], 'geography':row['geography'],
                                    'source_url':row['source_url']} for role, row in data['roles'].items()},
                'options':options, 'source_hashes':dict(data.get('source_hashes', {})),
                'interpretation':SCOPE_NOTE,
                'rounding':'ROUND_HALF_UP to cents at upfront components, contingency, and each annual recurring category; totals sum the displayed rounded components.',
                'exclusions':['Taxes and payment-processing charges', 'Revenue, savings, or ROI',
                              'Financing, discounting, and inflation adjustment', 'Downtime, exit, and unpriced add-on costs'],
                'time_basis':'Full nominal-dollar years. Recurring costs begin in year 1; growth applies from year 2. Baseline employee wages retain their published reference period.'}


def sensitivity(scenario, data=None):
    """One-factor deterministic scenarios; no probabilities or forecast ranges."""
    scenario = validate_scenario(scenario)
    data = load_data() if data is None else _validated_data(data)
    labels = [('custom', 'Custom build')] + [(p['id'], p['vendor'] + ' ' + p['plan']) for p in data['plans']]
    points = []
    for multiplier in ('0.5', '0.75', '1', '1.25', '1.5', '2'):
        hours = Decimal(scenario['developer_hours']) * Decimal(multiplier)
        if hours > Decimal('100000'):
            reason = 'This sensitivity point exceeds the model limit of 100,000 one-time developer hours.'
            points.append({'multiplier':multiplier, 'developer_hours':_canonical(hours), 'reason':reason,
                           'options':[{'id':identifier, 'total_cost':None, 'available':False, 'reason':reason}
                                      for identifier, _label in labels]})
            continue
        changed = {**scenario, 'developer_hours':_canonical(hours)}
        # A six-decimal input multiplied by 1.25 may have eight fractional
        # places. Keep that exact internal product instead of silently rounding
        # hours or rejecting an otherwise valid user scenario.
        result = _calculate_canonical(changed, data)
        points.append({'multiplier':multiplier, 'developer_hours':_canonical(hours), 'reason':None,
                       'options':[{'id':option['id'], 'total_cost':option['total_cost'],
                                   'available':option['available'], 'reason':option['reason']}
                                  for option in result['options']]})
    return {'variable':'developer_hours_multiplier', 'points':points,
            'note':'Only one-time developer hours change. Annual maintenance hours, all other inputs, and captured prices stay fixed. These are deterministic what-if scenarios, not confidence intervals or predictions.'}
