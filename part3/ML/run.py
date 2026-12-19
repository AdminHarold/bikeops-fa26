# Zhijia Liu | Database Systems Project Part III
# Deterministic prototype; no real operator maintenance labels are available.
import argparse, hashlib, json, platform
from pathlib import Path
import joblib, numpy as np, pandas as pd, sklearn
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.metrics import accuracy_score, balanced_accuracy_score, classification_report, confusion_matrix
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
EXPECTED={'curated/public_trip_sample.csv':'98308a83b5683b58fbd3cd7d3d659e30521060982f27b7842069cfd632095f6b',
'curated/weather_daily_sample.csv':'e683ac9d1b4dcd0907ffc87e08e1dbca3a32b675c05cdc7e55f26749435157e2',
'raw/synthetic_maintenance/ticket_501.txt':'0d96cc96bfc527833f564cfc0cd51dd2cd9bbccdd6217d96167276770af34292'}
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--lake',type=Path,default=ROOT/'Data_Lake'); ap.add_argument('--out',type=Path,default=ROOT/'Evidence'/'Analytics'); args=ap.parse_args()
    lake,out=args.lake,args.out; out.mkdir(parents=True,exist_ok=True)
    checks={f:sha(lake/f) for f in EXPECTED}
    assert checks==EXPECTED, 'Part II source checksum mismatch; review provenance before training'
    notes=pd.read_csv(ROOT/'ML'/'synthetic_notes.csv'); assert notes.note_id.is_unique and notes.text.str.lower().is_unique
    assert set(notes.split)=={'train','test'} and set(notes.label)=={'safety','routine'}
    train=notes[notes.split=='train']; test=notes[notes.split=='test']
    assert set(train.text).isdisjoint(test.text)
    model=Pipeline([('features',FeatureUnion([('word',TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True)),('char',TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),sublinear_tf=True))])),('clf',LogisticRegression(C=2,random_state=42,max_iter=1000))])
    model.fit(train.text,train.label); pred=model.predict(test.text)
    baseline=DummyClassifier(strategy='most_frequent').fit(train.text,train.label).predict(test.text)
    cm=confusion_matrix(test.label,pred,labels=['routine','safety'])
    res={'model_version':'maintenance_tfidf_lr_v1','source_hashes':checks,'training_fixture_sha256':sha(ROOT/'ML'/'synthetic_notes.csv'),'python':platform.python_version(),'sklearn':sklearn.__version__,'train_n':len(train),'test_n':len(test),'test_accuracy':float(accuracy_score(test.label,pred)),'balanced_accuracy':float(balanced_accuracy_score(test.label,pred)),'baseline_accuracy':float(accuracy_score(test.label,baseline)),'confusion_matrix_labels':['routine','safety'],'confusion_matrix':cm.tolist(),'test_classification_report':classification_report(test.label,pred,output_dict=True,zero_division=0)}
    # Only the observed problem is used, not the action requested or IDs.
    note=(lake/'raw/synthetic_maintenance/ticket_501.txt').read_text()
    line=next(x.split(':',1)[1].strip() for x in note.splitlines() if x.startswith('Observed problem:'))
    classes=list(model.classes_); prob=float(model.predict_proba([line])[0,classes.index('safety')]); label=str(model.predict([line])[0]);
    res['part2_note']={'attachment_id':601,'ticket_id':501,'input':line,'predicted_label':label,'safety_score':prob,'review_required':True,'recommended_action':'Technician review before returning bicycle to service','ground_truth':'unknown; synthetic source note'}
    (out/'metrics.json').write_text(json.dumps(res,indent=2)+'\n'); joblib.dump(model,out/'maintenance_model.joblib')
    test.assign(prediction=pred,safety_score=model.predict_proba(test.text)[:,classes.index('safety')]).to_csv(out/'test_predictions.csv',index=False)
    # Model output is advisory; preserve checksum and version for database lineage.
    pd.DataFrame([{'attachment_id':601,'model_version':res['model_version'],'source_sha256':checks['raw/synthetic_maintenance/ticket_501.txt'],'model_sha256':sha(out/'maintenance_model.joblib'),'predicted_label':label,'safety_score':round(prob,8)}]).to_csv(out/'note_prediction.csv',index=False)
    # Aggregate only the observed public sample, never infer missing days are zero demand.
    t=pd.read_csv(lake/'curated/public_trip_sample.csv',dtype={'external_ride_id':str,'raw_start_code':str,'raw_end_code':str}); w=pd.read_csv(lake/'curated/weather_daily_sample.csv')
    assert len(t)==300 and t.external_ride_id.is_unique and len(w)==31 and w.observation_date.is_unique
    t['started_at']=pd.to_datetime(t.started_at,format='mixed'); t['ended_at']=pd.to_datetime(t.ended_at,format='mixed'); assert (t.ended_at>=t.started_at).all()
    t['day']=t.started_at.dt.strftime('%Y-%m-%d'); t['end_day']=t.ended_at.dt.strftime('%Y-%m-%d'); t['duration_min']=(t.ended_at-t.started_at).dt.total_seconds()/60
    daily=t.groupby('day').agg(sample_departures=('external_ride_id','size'),median_duration_min=('duration_min','median')).reset_index().merge(w,left_on='day',right_on='observation_date',how='left',validate='one_to_one'); assert daily.mean_temperature_c.notna().all()
    daily.to_csv(out/'public_daily_summary.csv',index=False)
    a=t.dropna(subset=['raw_start_code']).groupby(['day','raw_start_code']).size().rename('sample_departures').reset_index().rename(columns={'raw_start_code':'station_code'})
    b=t.dropna(subset=['raw_end_code']).groupby(['end_day','raw_end_code']).size().rename('sample_arrivals').reset_index().rename(columns={'end_day':'day','raw_end_code':'station_code'})
    station=a.merge(b,on=['day','station_code'],how='outer').fillna(0); station[['sample_departures','sample_arrivals']]=station[['sample_departures','sample_arrivals']].astype(int); station['net_departures']=station.sample_departures-station.sample_arrivals; station.sort_values(['day','station_code']).to_csv(out/'public_station_day.csv',index=False)
    plt.figure(figsize=(9,3.8)); plt.bar(daily.day,daily.sample_departures); plt.xticks(rotation=60,ha='right'); plt.ylabel('Trips in sample'); plt.title('Observed Citi Bike sample by start day (not total demand)'); plt.tight_layout(); plt.savefig(out/'sample_daily.png',dpi=150); plt.close()
    fig,ax=plt.subplots(figsize=(4.2,3.5)); im=ax.imshow(cm,cmap='Blues'); ax.set_xticks([0,1],['routine','safety']); ax.set_yticks([0,1],['routine','safety']); ax.set_xlabel('Predicted'); ax.set_ylabel('Synthetic label'); ax.set_title('Held-out synthetic notes');
    for i in range(2):
        for j in range(2): ax.text(j,i,str(cm[i,j]),ha='center',va='center',color='white' if cm[i,j]>cm.max()/2 else 'black')
    fig.tight_layout(); fig.savefig(out/'confusion_matrix.png',dpi=150); plt.close(fig)
    res['public_sample']={'trip_count':len(t),'weather_count':len(w),'observed_start_days':len(daily),'sample_start_min':str(t.started_at.min()),'sample_start_max':str(t.started_at.max()),'missing_start_codes':int(t.raw_start_code.isna().sum()),'missing_end_codes':int(t.raw_end_code.isna().sum()),'station_day_rows':len(station),'station_departure_total':int(station.sample_departures.sum()),'station_arrival_total':int(station.sample_arrivals.sum())}
    assert station.sample_departures.sum()==t.raw_start_code.notna().sum() and station.sample_arrivals.sum()==t.raw_end_code.notna().sum()
    (out/'metrics.json').write_text(json.dumps(res,indent=2)+'\n'); print(json.dumps(res,indent=2))
if __name__=='__main__': main()
