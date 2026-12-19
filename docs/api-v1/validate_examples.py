"""Validate the public API fixture against the versioned schema (pip install jsonschema)."""
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

HERE = Path(__file__).resolve().parent
spec = json.loads((HERE / 'openapi.json').read_text(encoding='utf-8'))
catalog = json.loads((HERE / 'examples/catalog-2026.json').read_text(encoding='utf-8'))
error = json.loads((HERE / 'examples/error.json').read_text(encoding='utf-8'))


def validate(name, payload):
    schema = {
        '$schema': 'https://json-schema.org/draft/2020-12/schema',
        '$ref': '#/components/schemas/' + name,
        'components': spec['components'],
    }
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(payload)


def check_refs(node):
    if isinstance(node, dict):
        if '$ref' in node:
            ref = node['$ref']
            assert ref.startswith('#/'), ref
            target = spec
            for key in ref[2:].split('/'):
                target = target[key.replace('~1', '/').replace('~0', '~')]
        for v in node.values():
            check_refs(v)
    elif isinstance(node, list):
        for v in node:
            check_refs(v)


for name, schema in spec['components']['schemas'].items():
    Draft202012Validator.check_schema(schema)
check_refs(spec)
validate('Catalog', catalog)
validate('Metadata', catalog['metadata'])
validate('AttributionSet', catalog['attributions'])
validate('Error', error)
for center in catalog['centers']:
    validate('Center', center)
    assert center['ownership']['code'] == 'public'
    assert set(center['features']) == set(center['feature_evidence'])
    if center['education_offer']:
        assert center['education_offer']['academic_year'] == catalog['academic_year']
        meta = catalog['metadata']
        levels = {x['code'] for x in meta['education_levels']}
        options = {x['code']: x['level'] for x in meta['education_options']}
        for level in center['education_offer']['levels']:
            assert level['code'] in levels
            for option in level['options']:
                assert options[option['code']] == level['code']
        programs = {x['code'] for x in meta['fp_programs']}
        assert all(x['code'] in programs for x in center['education_offer']['fp_programs'])
assert catalog['features'] == catalog['metadata']['features']
assert catalog['attributions']['academic_year'] == catalog['academic_year']
specialties = {x['code']: x['body'] for x in catalog['metadata']['teaching_specialties']}
for relation in catalog['attributions']['attributions']:
    assert specialties[relation['specialty']['code']] == relation['specialty']['body']
    assert relation['first_year'] <= catalog['year']
    assert relation['last_year'] is None or relation['last_year'] >= catalog['year']
version = catalog.pop('version')
assert version == hashlib.sha256(json.dumps(
    catalog, ensure_ascii=False, sort_keys=True, separators=(',', ':')
).encode()).hexdigest()
print('OK: esquemas, referencias, exemplos, integridade de códigos e hash do catálogo.')
