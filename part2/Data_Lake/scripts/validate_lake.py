import csv, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
files=[p for p in ROOT.rglob('*') if p.is_file() and p.suffix.lower() in ('.txt','.csv','.json')
       and not p.name.startswith('.')]
records=[]
for p in sorted(files):
    raw=p.read_bytes()
    records.append({'path':str(p.relative_to(ROOT)),'bytes':len(raw),
                    'sha256':hashlib.sha256(raw).hexdigest()})
# Additional checks for public collection: only call it complete if both sources exist.
manifest_path=ROOT/'manifests'/'real_public_collection_manifest.json'
public_complete=False
if manifest_path.exists():
    data=json.loads(manifest_path.read_text())
    names={r.get('dataset') for r in data.get('records',[])}
    public_complete={'Citi Bike trip history','NOAA NCEI Daily Summaries'} <= names
    for r in data.get('records',[]):
        if r.get('source_rows_are_real') is not True:
            raise ValueError('Manifest includes a non-real dataset represented as real')
        for key in ('raw_sample_file','raw_file','curated_file'):
            if key in r and not (ROOT / r[key]).is_file():
                raise FileNotFoundError('Missing source sample: '+r[key])
print('LAKE AUDIT:')
for r in records: print(r['path'],r['bytes'],'bytes',r['sha256'][:12])
print('REAL PUBLIC COLLECTION COMPLETE:',public_complete)
print('UNSTRUCTURED MAINTENANCE NOTE:',(ROOT/'raw/synthetic_maintenance/ticket_501.txt').exists())
if not public_complete:
    print('NOTICE: Real source collection still needs to run. Synthetic demos do not fulfill this item.')
