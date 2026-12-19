import csv, hashlib, json
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parents[1]
MODEL=ROOT.parent/'Logical_Model'


def q(x):
    if x is None or str(x)=='' : return 'NULL'
    return "'"+str(x).replace("'","''").replace('\\','\\\\')+"'"

def timestamp(s):
    if not s: return None
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None: d=d.replace(tzinfo=ZoneInfo('America/New_York'))
    return d.isoformat()

manifest=ROOT/'manifests'/'real_public_collection_manifest.json'
if not manifest.exists(): raise SystemExit('ERROR: first collect REAL public datasets with collect_public_data.py')
data=json.loads(manifest.read_text())
entries={r['dataset']:r for r in data.get('records',[])}
if not {'Citi Bike trip history','NOAA NCEI Daily Summaries'}<=entries.keys():
    raise SystemExit('ERROR: missing actual Citi Bike or NOAA evidence in manifest')
triprows=list(csv.DictReader((ROOT/entries['Citi Bike trip history']['curated_file']).open()))
weatherrows=list(csv.DictReader((ROOT/entries['NOAA NCEI Daily Summaries']['curated_file']).open()))
if not triprows or not weatherrows:raise SystemExit('ERROR: empty sample')
for name,r in entries.items():
    rawf=ROOT/r['raw_sample_file'] if 'raw_sample_file' in r else ROOT/r['raw_file']
    expected=r['raw_sample_sha256'] if 'raw_sample_sha256' in r else r['raw_sha256']
    if hashlib.sha256(rawf.read_bytes()).hexdigest()!=expected:
        raise SystemExit('ERROR: raw file hash mismatch for '+name)

lines=['-- Generated only from actual public files listed in real_public_collection_manifest.json.',
       '-- This file links real public observation rows to source batches; station references are NULL.',
       '-- Make sure original synthetic fixture SQL (03) was loaded first.',
       'BEGIN;','SET search_path=bikeshare,public;']
for dataset_id,r in [(3,entries['Citi Bike trip history']),(4,entries['NOAA NCEI Daily Summaries'])]:
    try:
        if dataset_id==3:
            dates=[timestamp(x['started_at']) for x in triprows]
        else:dates=[x['observation_date']+'T00:00:00+00:00' for x in weatherrows]
        start=min(dates);end=max(dates)
    except Exception as e:raise SystemExit('ERROR: invalid dates '+str(e))
    sha=r['raw_sample_sha256'] if dataset_id==3 else r['raw_sha256']
    # Stores the new batch identifier in a psql variable via RETURNING.
    var='trip_batch' if dataset_id==3 else 'weather_batch'
    lines.append("INSERT INTO ingestion_batch(dataset_id,collected_at,range_start,range_end,checksum,status) VALUES ("+
                 f"{dataset_id}, now(), {q(start)}::timestamptz,{q(end)}::timestamptz,{q(sha)},'validated') RETURNING batch_id AS {var};")
    # Using psql \gset immediately after a query would require avoiding semicolon above.
    lines[-1]=lines[-1].removesuffix(';')
    lines.append('\\gset')
    if dataset_id==3:
        for x in triprows:
            lines.append('INSERT INTO public_trip_observation(batch_id,dataset_id,external_ride_id,raw_start_code,raw_end_code,started_at,ended_at) VALUES ('+
                   f":trip_batch,3,{q(x['external_ride_id'])},{q(x['raw_start_code'])},{q(x['raw_end_code'])},"+
                   f"{q(timestamp(x['started_at']))}::timestamptz,{q(timestamp(x['ended_at']))}::timestamptz) "+
                   'ON CONFLICT (dataset_id,external_ride_id) DO NOTHING;')
    else:
        for x in weatherrows:
            def nv(v):
                if v in (None,''):return 'NULL'
                return str(float(v))
            lines.append('INSERT INTO weather_observation(batch_id,observation_date,weather_site,precipitation,mean_temperature,units) VALUES ('+
                f":weather_batch,{q(x['observation_date'])}::date,{q(x['weather_site'])},{nv(x['precipitation_mm'])},{nv(x['mean_temperature_c'])},'Celsius;millimeters') ON CONFLICT DO NOTHING;")
lines.append('COMMIT;')
lines.append('-- End of actual public sample import. Reference IDs remain NULL until verified mappings exist.')
p=MODEL/'05_import_real_public.sql';p.write_text('\n'.join(lines)+'\n')
print('Created',p,'trip rows',len(triprows),'weather rows',len(weatherrows))
