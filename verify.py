"""Verify the bundled real data, file manifest, and recorded evidence offline.

This validates stored evidence; unittest and analyze.py execute the checks anew.
Checksums detect accidental changes, not replacement of files and the manifest
together by an attacker.
"""
from pathlib import Path
import hashlib
import json

from core import load_data
from prepare_wages import verify_data

ROOT = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    manifest = json.loads((ROOT / 'SHA256SUMS.json').read_text())
    for name, expected in manifest.items():
        path = ROOT / name
        if not path.is_file() or digest(path) != expected:
            raise ValueError(f'Published file differs from its snapshot: {name}')
    wages = verify_data(ROOT / 'data')
    data = load_data(ROOT / 'data')
    tests = json.loads((ROOT / 'results/test_report.json').read_text())
    if not tests['successful'] or tests['failures'] or tests['errors'] or tests['skipped']:
        raise ValueError('Recorded test run did not fully pass')
    if tests['tests_run'] != len(tests['test_ids']):
        raise ValueError('Recorded test count differs from test identities')
    for name, expected in tests['source_sha256'].items():
        if digest(ROOT / name) != expected:
            raise ValueError(f'Source changed since the recorded test run: {name}')
    report = json.loads((ROOT / 'results/analysis.json').read_text())
    checks = report['verification']['checks']
    if report['verification']['failed'] or not all(c['passed'] for c in checks):
        raise ValueError('Recorded analysis contains a failed check')
    if report['verification']['passed'] != len(checks):
        raise ValueError('Recorded analysis check count is inconsistent')
    if report['observed_inputs']['source_hashes'] != {'data/'+name: value for name, value in data['source_hashes'].items()}:
        raise ValueError('Analysis used different source observations')
    if report['observed_inputs']['wage_observations'] != wages['record_count']:
        raise ValueError('Analysis and original wage record counts differ')
    notebook = json.loads((ROOT / 'notebooks/Software_Acquisition_Walkthrough.ipynb').read_text())
    code_cells = [c for c in notebook['cells'] if c['cell_type'] == 'code']
    if any(c.get('execution_count') is None for c in code_cells):
        raise ValueError('Published notebook contains an unexecuted code cell')
    if any(o['output_type'] == 'error' for c in code_cells for o in c.get('outputs', [])):
        raise ValueError('Published notebook contains an execution error')
    print(json.dumps({'status':'passed', 'published_files_checked':len(manifest),
                      'real_wage_observations':wages['record_count'],
                      'captured_software_plans':len(data['plans']),
                      'recorded_tests_passed':tests['tests_run'],
                      'reconciliation_checks_passed':len(checks),
                      'executed_notebook_cells':len(code_cells)}, indent=2))


if __name__ == '__main__':
    main()
