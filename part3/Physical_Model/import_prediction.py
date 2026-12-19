# Zhijia Liu | Convert verified model output to an idempotent SQL insert.
import csv, hashlib, re, sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
folder=Path(sys.argv[1]) if len(sys.argv)>1 else root/'Evidence'/'Analytics'
rows=list(csv.DictReader((folder/'note_prediction.csv').open()))
assert len(rows)==1
r=rows[0]; assert r['attachment_id']=='601'; assert r['predicted_label'] in ('safety','routine')
assert re.fullmatch('[a-z0-9_]+',r['model_version']); assert all(re.fullmatch('[0-9a-f]{64}',r[k]) for k in ('source_sha256','model_sha256'))
assert r['model_sha256']==hashlib.sha256((folder/'maintenance_model.joblib').read_bytes()).hexdigest()
assert r['source_sha256']==hashlib.sha256((root/'Data_Lake'/'raw'/'synthetic_maintenance'/'ticket_501.txt').read_bytes()).hexdigest()
score=float(r['safety_score']); assert 0<=score<=1
print('SET search_path=bikeshare,public;')
print("INSERT INTO maintenance_note_prediction(attachment_id,model_version,source_sha256,model_sha256,predicted_label,safety_score) VALUES "
      f"(601,'{r['model_version']}','{r['source_sha256']}','{r['model_sha256']}','{r['predicted_label']}',{score:.8f}) "
      "ON CONFLICT (attachment_id,model_version,source_sha256,model_sha256) DO NOTHING;")
