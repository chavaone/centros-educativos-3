"""Read the historical JavaScript data as data, never execute it."""
import re
import json5


def parse_legacy(text):
    text = text.lstrip('\ufeff').strip()
    text = re.sub(r'^\s*(?:var|let|const)\s+raw_centers_db\s*=\s*', '', text, count=1)
    if text.endswith(';'):
        text = text[:-1]
    data = json5.loads(text, allow_duplicate_keys=False)
    if not isinstance(data, list) or not data or any(not isinstance(row, dict) for row in data):
        raise ValueError('Expected a non-empty list of center objects')
    seen = set()
    for index, row in enumerate(data, start=1):
        raw = row.get('cod')
        # Legacy JavaScript uses scientific notation for some integer codes.
        # Never round fractional values or accept NaN/Infinity.
        if type(raw) is float and raw.is_integer():
            raw = int(raw)
        code = str(raw) if type(raw) in (str, int) else ''
        if not re.fullmatch(r'[0-9]{8}', code):
            raise ValueError(f'Invalid center code at row {index}: {row.get("cod")!r}')
        if code in seen:
            raise ValueError(f'Duplicate center code at row {index}: {code}')
        seen.add(code)
        row['cod'] = code
    return data
