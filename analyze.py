"""Recompute modeled acquisition costs from captured real input observations.

This is a deterministic scenario analysis, not observed business expenditure,
realized savings, or a recommendation to purchase a particular product.
"""
from __future__ import annotations

import argparse
import csv
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path

from core import VERSION, calculate, default_scenario, load_data, sensitivity
from prepare_wages import verify_data

ROOT = Path(__file__).resolve().parent
CENT = Decimal('0.01')
ROLES = ('analyst', 'developer', 'tester', 'support')


def rounded(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def money(value):
    return format(rounded(value), '.2f')


def independent_components(scenario, data, annual_subscription=None):
    """Reference calculations using original observations and explicit formulas.

    No production costing or rounding helpers are used. None selects the
    custom-build alternative; a Decimal selects a subscription alternative.
    """
    number = lambda key: Decimal(str(scenario[key]))
    rates = {role: Decimal(data['roles'][role]['median_hourly']) for role in ROLES}
    load = 1 + number('overhead_pct') / 100
    if annual_subscription is None:
        direct = sum(number(role + '_hours') * rates[role] for role in ROLES)
        subtotal = rounded(direct * load) + rounded(number('build_tools_upfront')) + rounded(number('build_migration_upfront'))
        upfront = subtotal + rounded(subtotal * number('contingency_pct') / 100)
        labor = (number('build_annual_maintenance_hours') * rates['developer']
                 + number('build_annual_support_hours') * rates['support']) * load
        other = number('build_annual_hosting')
        annual_subscription = Decimal('0')
    else:
        upfront = rounded((number('buy_setup_hours') * rates['analyst']
                           + number('buy_training_hours') * rates['support']) * load
                          + number('buy_migration_upfront'))
        labor = number('buy_annual_admin_hours') * rates['support'] * load
        other = number('buy_annual_integration_cost')
    cumulative = Decimal('0')
    rows = []
    for year in range(1, scenario['years'] + 1):
        components = {
            'upfront': upfront if year == 1 else Decimal('0'),
            'labor': rounded(labor * (1 + number('labor_growth_pct') / 100) ** (year - 1)),
            'hosting_or_integration': rounded(other * (1 + number('other_growth_pct') / 100) ** (year - 1)),
            'subscription': rounded(annual_subscription * (1 + number('subscription_growth_pct') / 100) ** (year - 1)),
        }
        total = sum(components.values())
        cumulative += total
        rows.append({'year': year, **{key: money(value) for key, value in components.items()},
                     'total': money(total), 'cumulative': money(cumulative)})
    return {'upfront': money(upfront), 'rows': rows, 'total': money(cumulative)}


def plan_subscription(plan, scenario):
    """Independently select a documented capacity tier; never extrapolate."""
    if plan['user_limit'] is None or scenario['users'] > plan['user_limit']:
        return None
    if plan['capacity_kind'] == 'appointments':
        candidates = [tier for tier in plan['tiers']
                      if tier['max_appointments'] is not None
                      and tier['max_appointments'] >= scenario['appointments_per_month']]
        if not candidates:
            return None
        tier = min(candidates, key=lambda item: item['max_appointments'])
    else:
        tier = plan['tiers'][0]
    value = tier['annual_usd'] if scenario['billing'] == 'annual' else tier['monthly_usd']
    if value is None:
        return None
    return Decimal(value) * (1 if scenario['billing'] == 'annual' else 12)


def run_analysis():
    data = load_data()
    scenario = default_scenario()
    result = calculate(scenario, data)
    sweep = sensitivity(scenario, data)
    checks = []

    def check(name, passed, observed=None):
        item = {'name': name, 'passed': bool(passed)}
        if observed is not None:
            item['observed'] = observed
        checks.append(item)
        if not passed:
            raise AssertionError('Analysis reconciliation failed: ' + name)

    wage_verification = verify_data(ROOT / 'data')
    check('Bundled wage CSV reconstructs exactly from the retained official source workbook',
          wage_verification['status'] == 'passed')
    with (ROOT / 'data/wages.csv').open(newline='', encoding='utf-8') as handle:
        captured_wages = list(csv.DictReader(handle))
    check('Loaded benchmark count matches the captured wage CSV',
          len(data['wages']) == len(captured_wages), len(captured_wages))
    by_code = {row['occupation_code']: row for row in captured_wages}
    check('Captured occupation codes are unique', len(by_code) == len(captured_wages))
    check('Every modeled role uses its captured occupation and hourly median',
          all(data['roles'][role]['median_hourly'] == by_code[data['roles'][role]['occupation_code']]['median_hourly']
              and Decimal(data['roles'][role]['median_hourly']) > 0 for role in ROLES))
    captured_prices = json.loads((ROOT / 'data/prices.json').read_text())
    def equivalent_plan(loaded, captured):
        if {key:value for key,value in loaded.items() if key != 'tiers'} != {key:value for key,value in captured.items() if key != 'tiers'}:
            return False
        if len(loaded['tiers']) != len(captured['tiers']):
            return False
        for left, right in zip(loaded['tiers'], captured['tiers']):
            if left['max_appointments'] != right['max_appointments']:
                return False
            for key in ('monthly_usd', 'annual_usd'):
                if left[key] is None or right[key] is None:
                    if left[key] != right[key]:
                        return False
                elif Decimal(left[key]) != Decimal(right[key]):
                    return False
        return True

    check('Loaded plans preserve captured metadata, capacity, and numeric price observations',
          len(data['plans']) == len(captured_prices['plans'])
          and all(equivalent_plan(loaded, captured) for loaded, captured in zip(data['plans'], captured_prices['plans'])))

    references = {}
    for option in result['options']:
        if option['id'] == 'custom':
            reference = independent_components(scenario, data)
        else:
            plan = next(item for item in data['plans'] if item['id'] == option['id'])
            amount = plan_subscription(plan, scenario)
            check(option['id'] + ': availability follows documented users and pricing capacity',
                  option['available'] == (amount is not None))
            if amount is None:
                check(option['id'] + ': unavailable prices are not modeled as zero',
                      option['total_cost'] is None and not option['annual_rows'])
                continue
            reference = independent_components(scenario, data, amount)
        references[option['id']] = reference
        check(option['id'] + ': upfront cost matches independent component arithmetic',
              option['upfront_total'] == reference['upfront'])
        check(option['id'] + ': every annual component and cumulative total reconciles',
              option['annual_rows'] == reference['rows'] and option['total_cost'] == reference['total'])
        check(option['id'] + ': implementation appears once and recurring costs begin in year one',
              Decimal(option['annual_rows'][0]['upfront']) == Decimal(option['upfront_total'])
              and all(Decimal(row['upfront']) == 0 for row in option['annual_rows'][1:])
              and Decimal(option['annual_rows'][0]['labor']) > 0)

    zero_scenario = {**scenario, 'labor_growth_pct':'0', 'subscription_growth_pct':'0', 'other_growth_pct':'0'}
    zero = calculate(zero_scenario, data)
    check('Zero-growth totals equal upfront plus horizon times first-year recurring cost',
          all(Decimal(option['total_cost']) == Decimal(option['upfront_total']) + scenario['years']
              * sum(Decimal(option['annual_rows'][0][key]) for key in ('labor','hosting_or_integration','subscription'))
              for option in zero['options'] if option['available']))
    check('Zero growth produces identical recurring components in every year',
          all(all(tuple(row[key] for key in ('labor','hosting_or_integration','subscription'))
                      == tuple(option['annual_rows'][0][key] for key in ('labor','hosting_or_integration','subscription'))
                      for row in option['annual_rows']) for option in zero['options'] if option['available']))

    baseline_point = next(point for point in sweep['points'] if Decimal(point['multiplier']) == 1)
    baseline_totals = {option['id']:option['total_cost'] for option in result['options']}
    check('Sensitivity at a multiplier of one reproduces the baseline',
          {option['id']:option['total_cost'] for option in baseline_point['options']} == baseline_totals)
    check('Changing one-time development effort leaves subscription alternatives unchanged',
          all(option['total_cost'] == baseline_totals[option['id']] for point in sweep['points']
              for option in point['options'] if option['id'] != 'custom'))
    build_totals = [Decimal(next(option['total_cost'] for option in point['options'] if option['id'] == 'custom'))
                    for point in sweep['points']]
    check('Default build cost increases with the stated development-effort sweep',
          all(later > earlier for earlier, later in zip(build_totals, build_totals[1:])))

    monthly_scenario = {**scenario, 'billing':'monthly'}
    monthly = calculate(monthly_scenario, data)
    check('Changing subscription billing leaves the custom-build alternative unchanged',
          monthly['options'][0] == result['options'][0])
    for option in monthly['options'][1:]:
        plan = next(item for item in data['plans'] if item['id'] == option['id'])
        amount = plan_subscription(plan, monthly_scenario)
        if amount is not None:
            reference = independent_components(monthly_scenario, data, amount)
            check(option['id'] + ': monthly subscription uses twelve payments per modeled year',
                  option['annual_rows'] == reference['rows'])

    return {
        'report_version': 1,
        'model_version': VERSION,
        'analysis_type': 'Modeled full-year acquisition cost scenarios using real wage and advertised-price observations',
        'interpretation': 'All costs below are calculated estimates under editable assumptions; they are not observed project expenditure, realized savings, or verified product suitability.',
        'observed_inputs': {
            'wage_observations': len(captured_wages),
            'official_wage_source_verification': wage_verification,
            'wages_with_published_hourly_median': sum(bool(row['median_hourly']) for row in captured_wages),
            'wages_without_published_hourly_median': sum(not row['median_hourly'] for row in captured_wages),
            'subscription_plans': len(data['plans']),
            'price_tiers': sum(len(plan['tiers']) for plan in data['plans']),
            'source_hashes': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
                              for name in ('data/wages.csv','data/prices.json','data/wage_provenance.json','data/price_provenance.json')},
        },
        'baseline': result,
        'independent_reference_components': references,
        'zero_growth_scenario': zero,
        'monthly_billing_scenario': monthly,
        'development_effort_sensitivity': sweep,
        'verification': {'passed':sum(item['passed'] for item in checks),
                         'failed':sum(not item['passed'] for item in checks), 'checks':checks},
        'limitations': [
            'Occupation medians are reference-period employee wages, not contractor quotes or a forecast of hiring costs.',
            'Development hours, implementation work, overhead, maintenance, support, hosting, and growth are scenario assumptions.',
            'The same user and appointment volumes are held constant across all modeled years.',
            'Advertised prices are dated observations; promotions, taxes, unpriced add-ons, financing, downtime, and exit fees are excluded.',
            'Subscription capacity is checked only against documented modeled limits; it does not establish technical or operational suitability.',
            'The model does not measure productivity, benefits, ROI, regulatory fitness, implementation probability, or future vendor pricing.',
            'Sensitivity varies one input at a time; its range is not a probability distribution or statistical confidence interval.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'results/analysis.json')
    args = parser.parse_args()
    report = run_analysis()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False) + '\n', encoding='utf-8')
    print(json.dumps({'observed_inputs':report['observed_inputs'],
                      'modeled_costs':[{'option':item['label'],'available':item['available'],'upfront':item['upfront_total'],'horizon_total':item['total_cost']} for item in report['baseline']['options']],
                      'checks_passed':report['verification']['passed']}, indent=2))


if __name__ == '__main__':
    main()
