"""Verify or capture the real May 2025 BLS national wage benchmark.

The default is offline. Only Python's standard library is required: the XLSX
is read as ZIP/XML, without Excel, pandas, openpyxl, macros, or formula execution.
An explicit download writes to a separate empty directory, never the baseline.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / 'data'
SOURCE_URL = 'https://www.bls.gov/oes/special-requests/oesm25nat.zip'
LANDING_URL = 'https://www.bls.gov/oes/tables.htm'
METHODS_URL = 'https://www.bls.gov/oes/2025/may/oes_tec.htm'
COPYRIGHT_URL = 'https://www.bls.gov/opub/copyright-information.htm'
ARCHIVE_NAME = 'bls_oesm25nat.zip'
WORKBOOK_MEMBER = 'oesm25nat/national_M2025_dl.xlsx'
SHEET_NAME = 'national_M2025_dl'
REFERENCE_PERIOD = '2025-05'
GEOGRAPHY = 'United States (national, cross-industry)'
MAX_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_MEMBER_BYTES = 25 * 1024 * 1024
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL_NS = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
HEADERS = ['occupation_code', 'occupation_title', 'median_hourly',
           'reference_period', 'geography', 'source_url', 'hourly_p10',
           'hourly_p25', 'hourly_p75', 'hourly_p90', 'employment']
NUMERIC_FIELDS = {'median_hourly': 'H_MEDIAN', 'hourly_p10': 'H_PCT10',
                  'hourly_p25': 'H_PCT25', 'hourly_p75': 'H_PCT75',
                  'hourly_p90': 'H_PCT90', 'employment': 'TOT_EMP'}
ROLE_CODES = {'analyst': '15-1211', 'developer': '15-1252',
              'tester': '15-1253', 'support': '15-1232'}
SOURCE_MARKERS = {'', '*', '**', '#'}


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _member(archive: zipfile.ZipFile, name: str) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > MAX_MEMBER_BYTES:
        raise ValueError(f'Source member exceeds the supported size: {name}')
    return archive.read(info)


def _worksheet_rows(workbook: bytes) -> list[dict[str, str]]:
    """Resolve the named worksheet and read its literal cell values."""
    with zipfile.ZipFile(io.BytesIO(workbook)) as archive:
        root = ET.fromstring(_member(archive, 'xl/workbook.xml'))
        sheets = [s for s in root.findall('m:sheets/m:sheet', NS)
                  if s.get('name') == SHEET_NAME]
        if len(sheets) != 1:
            raise ValueError('Expected May 2025 national worksheet is missing or ambiguous.')
        relationship_id = sheets[0].get('{' + REL_NS + '}id')
        relationships = ET.fromstring(_member(archive, 'xl/_rels/workbook.xml.rels'))
        matching = [r for r in relationships if r.get('Id') == relationship_id]
        if len(matching) != 1 or matching[0].get('TargetMode') == 'External':
            raise ValueError('Unsupported worksheet relationship.')
        target = matching[0].get('Target', '')
        if '..' in PurePosixPath(target).parts or '\\' in target:
            raise ValueError('Unsupported worksheet path.')
        sheet_path = target.lstrip('/') if target.startswith('/') else 'xl/' + target
        shared = ET.fromstring(_member(archive, 'xl/sharedStrings.xml'))
        strings = [''.join(t.text or '' for t in element.findall('.//m:t', NS))
                   for element in shared]
        sheet = ET.fromstring(_member(archive, sheet_path))
        matrix = []
        for row in sheet.findall('m:sheetData/m:row', NS):
            values = {}
            for cell in row.findall('m:c', NS):
                address = cell.get('r', '')
                match = re.fullmatch(r'([A-Z]+)[1-9][0-9]*', address)
                if not match or cell.find('m:f', NS) is not None:
                    raise ValueError('Unexpected worksheet cell or formula in source data.')
                kind = cell.get('t', 'n')
                value = cell.findtext('m:v', default='', namespaces=NS)
                if kind == 's':
                    value = strings[int(value)]
                elif kind == 'inlineStr':
                    value = ''.join(t.text or '' for t in cell.findall('.//m:t', NS))
                elif kind not in {'n', 'b', 'str'}:
                    raise ValueError(f'Unsupported cell type: {kind}')
                values[match.group(1)] = value
            if values:
                matrix.append(values)
        if not matrix:
            raise ValueError('Source worksheet has no rows.')
        header = matrix[0]
        required = {'AREA', 'AREA_TYPE', 'AREA_TITLE', 'NAICS', 'OWN_CODE',
                    'OCC_CODE', 'OCC_TITLE', 'O_GROUP', *NUMERIC_FIELDS.values()}
        if not required <= set(header.values()) or len(set(header.values())) != len(header):
            raise ValueError('Unexpected source columns.')
        occupation_column = next(column for column, label in header.items() if label == 'OCC_CODE')
        return [{label: row.get(column, '') for column, label in header.items()}
                for row in matrix[1:] if row.get(occupation_column)]


def _number(value: str, *, integer=False) -> str:
    if value in SOURCE_MARKERS:
        return ''
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', value):
        raise ValueError(f'Unexpected source numeric value: {value!r}')
    number = Decimal(value)
    if number <= 0:
        raise ValueError('Published numeric observations must be positive.')
    if integer:
        if number != number.to_integral_value():
            raise ValueError('Employment observation is not an integer.')
        return str(int(number))
    rounded = number.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    # Excel serializes some two-decimal observations with binary floating-point
    # tails (for example 64.260000000000005). Accept only sub-nanodollar tails.
    if abs(number - rounded) > Decimal('0.000000001'):
        raise ValueError('Unexpected precision in source wage observation.')
    return format(rounded, '.2f')


def parse_source(content: bytes) -> tuple[list[dict[str, str]], dict]:
    """Select every source row marked detailed and preserve missingness."""
    if not 0 < len(content) <= MAX_ARCHIVE_BYTES:
        raise ValueError('Source archive is empty or exceeds the supported size.')
    with zipfile.ZipFile(io.BytesIO(content)) as outer:
        workbook = _member(outer, WORKBOOK_MEMBER)
    source = _worksheet_rows(workbook)
    selected = [row for row in source if row['O_GROUP'] == 'detailed']
    records = []
    for row in selected:
        if (row['AREA'], row['AREA_TYPE'], row['AREA_TITLE'], row['NAICS'], row['OWN_CODE']) != ('99', '1', 'U.S.', '000000', '1235'):
            raise ValueError('Unexpected geography, industry, or ownership scope.')
        code = row['OCC_CODE']
        if not re.fullmatch(r'[0-9]{2}-[0-9]{4}', code) or not row['OCC_TITLE']:
            raise ValueError('Invalid occupation code or title.')
        record = {'occupation_code': code, 'occupation_title': row['OCC_TITLE'],
                  'reference_period': REFERENCE_PERIOD, 'geography': GEOGRAPHY,
                  'source_url': SOURCE_URL}
        record.update({name: _number(row[field], integer=name == 'employment')
                       for name, field in NUMERIC_FIELDS.items()})
        records.append(record)
    records.sort(key=lambda row: row['occupation_code'])
    by_code = {row['occupation_code']: row for row in records}
    if not records or len(by_code) != len(records):
        raise ValueError('Selected occupation codes are empty or duplicated.')
    for role, code in ROLE_CODES.items():
        if code not in by_code or not by_code[code]['median_hourly']:
            raise ValueError(f'Required published median is missing: {role} / {code}')
    summary = {'source_rows': len(source), 'record_count': len(records),
               'occupation_levels': dict(sorted(Counter(row['O_GROUP'] for row in source).items())),
               'published_median_rows': sum(bool(row['median_hourly']) for row in records),
               'unavailable_median_rows': sum(not row['median_hourly'] for row in records),
               'source_nonnumeric_markers': {
                   name: dict(sorted(Counter(row[field] for row in selected
                                             if row[field] in SOURCE_MARKERS).items()))
                   for name, field in NUMERIC_FIELDS.items()},
               'role_medians': {role: {'occupation_code': code,
                                     'occupation_title': by_code[code]['occupation_title'],
                                     'median_hourly': by_code[code]['median_hourly']}
                                for role, code in ROLE_CODES.items()},
               'embedded_workbook': {'member': WORKBOOK_MEMBER, 'sha256': sha256(workbook),
                                     'bytes': len(workbook), 'sheet': SHEET_NAME}}
    return records, summary


def csv_bytes(records: list[dict[str, str]]) -> bytes:
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=HEADERS, lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    return output.getvalue().encode('utf-8')


def make_provenance(raw: bytes, normalized: bytes, summary: dict,
                    captured_at_utc: str) -> dict:
    return {'schema_version': 1, 'publisher': 'U.S. Bureau of Labor Statistics',
            'dataset_title': 'May 2025 National Occupational Employment and Wage Estimates',
            'source_url': SOURCE_URL, 'landing_url': LANDING_URL,
            'reference_period': REFERENCE_PERIOD, 'geography': GEOGRAPHY,
            'captured_at_utc': captured_at_utc,
            'selection': "O_GROUP == 'detailed'; national cross-industry, all reported ownership sectors",
            'transformation': 'Parse literal XLSX cells from the retained official ZIP; select detailed rows; retain original occupation codes and titles; format numeric hourly amounts to two decimals, allowing only sub-nanodollar Excel serialization tails; map unavailable or threshold-only markers to blank; sort by occupation code; write UTF-8 CSV.',
            'files': {ARCHIVE_NAME: {'sha256': sha256(raw), 'bytes': len(raw), 'source_url': SOURCE_URL},
                      'wages.csv': {'sha256': sha256(normalized), 'bytes': len(normalized)}},
            **summary,
            'license': {'status': 'BLS public-domain data', 'url': COPYRIGHT_URL,
                        'note': 'BLS states its published materials are public domain except previously copyrighted photographs and illustrations. This project attributes the data and does not reuse BLS emblems.'},
            'methodology_url': METHODS_URL,
            'source_markers': {'*': 'Wage estimate not available; can include annual-only occupations.',
                               '**': 'Employment estimate not available.',
                               '#': 'Wage equal to or greater than $115/hour or $239,200/year in the workbook field notes; not an exact amount.'},
            'limitations': [
                'These are published survey-based occupation estimates, not individual salaries, current job offers, contractor bill rates, or observed project invoices.',
                'Reference period is May 2025. Capture time does not make the estimates current December 2026 wages.',
                'The national cross-industry median is not specific to location, industry, experience, skill mix, or the project team.',
                'OEWS wages exclude employer supplementary benefits and several forms of premium pay; scenario overhead is a separate assumption.',
                'The source detailed designation includes OEWS combinations or broader occupations where more detailed estimates are unavailable.',
                'Unavailable hourly observations remain blank, never zero or an annual-wage/2080 imputation. Original markers and other fields remain in the exact source ZIP.',
                'Wage percentile observations are population wage distributions, not confidence intervals for a software project cost.',
                'Only four mapped role medians feed the default cost model; all 830 detailed source rows are retained for benchmark inspection.'
            ]}


def verify_data(directory: Path | str = DATA_DIR) -> dict:
    directory = Path(directory)
    provenance = json.loads((directory / 'wage_provenance.json').read_text(encoding='utf-8'))
    if provenance.get('schema_version') != 1 or provenance.get('source_url') != SOURCE_URL:
        raise ValueError('Unsupported wage provenance schema or source.')
    for name in (ARCHIVE_NAME, 'wages.csv'):
        content = (directory / name).read_bytes()
        expected = provenance['files'][name]
        if sha256(content) != expected['sha256'] or len(content) != expected['bytes']:
            raise ValueError(f'Wage file differs from its provenance: {name}')
    raw = (directory / ARCHIVE_NAME).read_bytes()
    records, summary = parse_source(raw)
    if csv_bytes(records) != (directory / 'wages.csv').read_bytes():
        raise ValueError('Normalized wages do not reproduce the retained primary source.')
    for key, value in summary.items():
        if provenance.get(key) != value:
            raise ValueError(f'Wage provenance summary differs: {key}')
    if provenance.get('reference_period') != REFERENCE_PERIOD or provenance.get('geography') != GEOGRAPHY:
        raise ValueError('Wage provenance period or geography differs.')
    return {'status': 'passed', 'record_count': len(records),
            'source_rows': summary['source_rows'],
            'published_median_rows': summary['published_median_rows'],
            'unavailable_median_rows': summary['unavailable_median_rows'],
            'source_sha256': sha256(raw), 'wages_sha256': sha256(csv_bytes(records)),
            'role_medians': summary['role_medians']}


def download(directory: Path | str) -> dict:
    directory = Path(directory)
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise ValueError('Download destination must be a new or empty directory.')
    request = urllib.request.Request(SOURCE_URL, headers={
        'User-Agent': 'SoftwareAcquisitionDecisionLab/1.0 (public-data portfolio research)'})
    with urllib.request.urlopen(request, timeout=60) as response:
        raw = response.read(MAX_ARCHIVE_BYTES + 1)
    captured = datetime.now(timezone.utc).isoformat(timespec='seconds')
    records, summary = parse_source(raw)
    normalized = csv_bytes(records)
    provenance = make_provenance(raw, normalized, summary, captured)
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in [(ARCHIVE_NAME, raw), ('wages.csv', normalized),
                          ('wage_provenance.json', (json.dumps(provenance, indent=2, sort_keys=True) + '\n').encode('utf-8'))]:
        with (directory / name).open('xb') as stream:
            stream.write(content)
    return verify_data(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, default=DATA_DIR)
    parser.add_argument('--download', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.download:
        if args.output is None:
            parser.error('--download requires --output pointing to a separate empty directory')
        report = download(args.output)
    else:
        if args.output is not None:
            parser.error('--output is used only with --download')
        report = verify_data(args.source_dir)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
