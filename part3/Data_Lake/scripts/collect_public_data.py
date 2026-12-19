import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import urlopen, Request
from urllib.parse import urlencode
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SOURCE_URL = 'https://citibikenyc.com/system-data'
NOAA_BASE = 'https://www.ncei.noaa.gov/access/services/data/v1'
STATION = 'USW00094728'

def digest_bytes(raw):
    return hashlib.sha256(raw).hexdigest()

def dump_csv(path, columns, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)

def sample_citibike(zip_path, limit):
    zip_path = Path(zip_path).expanduser().resolve()
    if not zip_path.exists():
        raise FileNotFoundError(zip_path)
    full_file_sha = hashlib.sha256()
    with zip_path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            full_file_sha.update(chunk)
    out = []
    raw_sample = []
    seen = set()
    raw_columns = None
    with ZipFile(zip_path) as z:
        for info in sorted(z.infolist(), key=lambda x: x.filename):
            if info.is_dir() or not info.filename.lower().endswith('.csv'):
                continue
            with z.open(info) as binary:
                text = io.TextIOWrapper(binary, encoding='utf-8-sig', errors='replace', newline='')
                reader = csv.DictReader(text)
                fields = reader.fieldnames or []
                required = {'ride_id','started_at','ended_at','start_station_id','end_station_id'}
                if not required.issubset(fields):
                    continue
                for row in reader:
                    ident = (row.get('ride_id') or '').strip()
                    if not ident or ident in seen:
                        continue
                    start = row.get('started_at','').strip()
                    end = row.get('ended_at','').strip()
                    if not start or not end:
                        continue
                    try:
                        datetime.fromisoformat(start.replace('Z','+00:00'))
                        datetime.fromisoformat(end.replace('Z','+00:00'))
                    except ValueError:
                        continue
                    seen.add(ident)
                    raw_sample.append(row)
                    raw_columns = fields
                    out.append({'external_ride_id': ident,
                                'raw_start_code':row.get('start_station_id','').strip(),
                                'raw_end_code':row.get('end_station_id','').strip(),
                                'started_at':start,'ended_at':end,
                                'source':'Citi Bike trip history'})
                    if len(out) >= limit: break
            if len(out) >= limit: break
    if not out:
        raise ValueError('No recent-format Citi Bike CSV rows recognized. Download a ZIP with ride_id and started_at columns.')
    raw_dest = ROOT/'raw'/'public_citibike'/'sample_as_published.csv'
    curated_dest = ROOT/'curated'/'public_trip_sample.csv'
    dump_csv(raw_dest,raw_columns,raw_sample)
    dump_csv(curated_dest,list(out[0]),out)
    return {'dataset':'Citi Bike trip history', 'source_page':SOURCE_URL,
            'local_zip_name':zip_path.name,'source_zip_sha256':full_file_sha.hexdigest(),
            'collected_at_utc':datetime.now(timezone.utc).isoformat(),
            'sampled_rows':len(out),'raw_sample_file':str(raw_dest.relative_to(ROOT)),
            'curated_file':str(curated_dest.relative_to(ROOT)),
            'raw_sample_sha256':digest_bytes(raw_dest.read_bytes()),
            'curated_sha256':digest_bytes(curated_dest.read_bytes()),
            'source_rows_are_real':True,
            'station_mapping':'UNRESOLVED; no synthetic operator station IDs assigned'}

def collect_noaa(start,end):
    params={'dataset':'daily-summaries','stations':STATION,
           'startDate':start,'endDate':end,'dataTypes':'TMAX,TMIN,PRCP',
           'units':'metric','format':'csv','includeAttributes':'false'}
    url=NOAA_BASE+'?'+urlencode(params)
    req=Request(url,headers={'User-Agent':'NYU-DB-Student-Prototype/1.0'})
    with urlopen(req, timeout=45) as res:
        raw=res.read()
    rows=list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    if not rows or 'DATE' not in rows[0]:
        raise ValueError('NOAA returned no expected daily-summary CSV rows')
    raw_path=ROOT/'raw'/'public_noaa'/'noaa_central_park_daily.csv'
    raw_path.parent.mkdir(parents=True,exist_ok=True)
    raw_path.write_bytes(raw)
    result=[]
    for r in rows:
        def number(field):
            try: return float(r[field]) if r.get(field) not in (None,'') else None
            except (TypeError,ValueError): return None
        maxi,mini=number('TMAX'),number('TMIN')
        tavg=(maxi+mini)/2 if maxi is not None and mini is not None else None
        prcp=number('PRCP')
        result.append({'weather_site':r.get('STATION',STATION),
                       'observation_date':r['DATE'],
                       'precipitation_mm':'' if prcp is None else prcp,
                       'mean_temperature_c':'' if tavg is None else round(tavg,2),
                       'temperature_method':'(TMAX+TMIN)/2; not measured TAVG',
                       'source':'NOAA NCEI daily summaries'})
    curated=ROOT/'curated'/'weather_daily_sample.csv'
    dump_csv(curated,list(result[0]),result)
    return {'dataset':'NOAA NCEI Daily Summaries','source_url':url,
            'station':STATION,'rows':len(result),
            'collected_at_utc':datetime.now(timezone.utc).isoformat(),
            'raw_file':str(raw_path.relative_to(ROOT)),
            'curated_file':str(curated.relative_to(ROOT)),
            'raw_sha256':digest_bytes(raw),
            'curated_sha256':digest_bytes(curated.read_bytes()),
            'source_rows_are_real':True,
            'temperature_method':'proxy average of NOAA TMAX and TMIN, not original TAVG'}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--citibike-zip',required=True,help='Original ZIP downloaded via Citi Bike System Data website')
    ap.add_argument('--limit',type=int,default=300)
    ap.add_argument('--start',default='2026-01-01')
    ap.add_argument('--end',default='2026-01-31')
    args=ap.parse_args()
    if args.limit < 1 or args.limit>10000: ap.error('--limit must be 1..10000')
    records=[]
    records.append(sample_citibike(args.citibike_zip,args.limit))
    try:
        records.append(collect_noaa(args.start,args.end))
    except Exception as exc:
        (ROOT/'manifests').mkdir(parents=True,exist_ok=True)
        (ROOT/'manifests'/'noaa_download_error.txt').write_text(str(exc)+'\n')
        print('NOAA download failed; real NOAA evidence NOT complete:',exc)
        raise
    manifest={'provenance':'ACTUAL_PUBLIC_SAMPLE','generated_at_utc':datetime.now(timezone.utc).isoformat(),
              'records':records, 'warning':'Public data is NOT joined to private fictional riders/bikes or stations'}
    mp=ROOT/'manifests'/'real_public_collection_manifest.json'
    mp.parent.mkdir(parents=True,exist_ok=True)
    mp.write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    print('PASS real public sources acquired and curated:',len(records))
    print('Manifest:',mp)
    for item in records: print(item['dataset'])

if __name__=='__main__': main()
