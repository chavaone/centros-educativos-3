"""Read the historical JavaScript data as data, never execute it."""
import re, json5

def parse_legacy(text):
    text=text.lstrip('\ufeff').strip()
    text=re.sub(r'^\s*(?:var|let|const)\s+raw_centers_db\s*=\s*','',text,count=1)
    if text.endswith(';'): text=text[:-1]
    data=json5.loads(text,allow_duplicate_keys=False)
    if not isinstance(data,list) or not data or any(not isinstance(row,dict) for row in data):
        raise ValueError('Expected a non-empty list of center objects')
    codes=[str(row.get('cod','')) for row in data]
    if any(not re.fullmatch(r'\d{8}',c) for c in codes) or len(codes)!=len(set(codes)):
        raise ValueError('Invalid or duplicate center codes')
    return data
