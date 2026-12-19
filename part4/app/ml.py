import csv, hashlib, io, json, sys, re
from pathlib import Path
import joblib
import sklearn
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, recall_score, confusion_matrix
ROOT = Path(__file__).resolve().parents[2]
P3 = ROOT/'part3'
sys.path.insert(0,str(P3/'ML'))
from review_triage import coverage_for, route

def digest(data): return hashlib.sha256(data).hexdigest()
def norm(text): return ' '.join(text.casefold().split())
def fixture():
    p=P3/'ML'/'synthetic_notes.csv'
    meta=json.loads((P3/'Evidence'/'Analytics'/'metrics.json').read_text())
    data=p.read_bytes()
    if digest(data)!=meta['training_fixture_sha256'] or sklearn.__version__!=meta['sklearn']:
        raise ValueError('Original training fixture or scikit-learn version mismatch')
    rows=list(csv.DictReader(io.StringIO(data.decode())))
    return data, [(r['text'],r['label']) for r in rows if r['split']=='train'], [(r['text'],r['label']) for r in rows if r['split']=='test']

def training_rows(reviews):
    data, train, test=fixture()
    blocked={norm(t) for t,_ in train+test}
    grouped={}
    for t,label in reviews:
        if norm(t) not in blocked: grouped.setdefault(norm(t),set()).add(label)
    accepted=sorted((t,next(iter(v))) for t,v in grouped.items() if len(v)==1)
    conflicts=sum(len(v)>1 for v in grouped.values())
    fingerprint=digest(json.dumps([digest(data),accepted],ensure_ascii=False,separators=(',',':')).encode())
    return fingerprint,train+accepted,test,{'added':len(accepted),'conflicts_excluded':conflicts,'train_n':len(train)+len(accepted),'test_n':len(test)}

def evaluate(model,test):
    x,y=zip(*test); p=model.predict(list(x)); return {'balanced_accuracy':float(balanced_accuracy_score(y,p)), 'safety_recall':float(recall_score(y,p,pos_label='safety')), 'confusion_matrix':confusion_matrix(y,p,labels=['routine','safety']).tolist()}

def gate(candidate, incumbent):
    return (candidate['balanced_accuracy']>=max(.875,incumbent['balanced_accuracy']) and candidate['safety_recall']>=max(.875,incumbent['safety_recall']))

def baseline():
    p=P3/'Evidence'/'Analytics'
    data=(p/'maintenance_model.joblib').read_bytes()
    row=next(csv.DictReader(io.StringIO((p/'note_prediction.csv').read_text())))
    if digest(data)!=row['model_sha256']: raise ValueError('Inherited model hash mismatch')
    fp,_,test,counts=training_rows([])
    model=load(data,row['model_sha256'])
    return row['model_version'],fp,data,{**counts,**evaluate(model,test),'gate':'inherited'}

def load(data,expected):
    if digest(data)!=expected: raise ValueError('Model artifact hash mismatch')
    return joblib.load(io.BytesIO(data))

def fit(train):
    x,y=zip(*train)
    model=Pipeline([('features',FeatureUnion([('word',TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True)),('char',TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),sublinear_tf=True))])),('clf',LogisticRegression(C=2,random_state=42,max_iter=1000))])
    model.fit(list(x),list(y)); buf=io.BytesIO(); joblib.dump(model,buf); return model,buf.getvalue()

def score(model,text):
    prob=float(model.predict_proba([text])[0,list(model.classes_).index('safety')]); label=str(model.predict([text])[0])
    cov=coverage_for(dict(model.named_steps['features'].transformer_list)['word'],text)
    priority,reason=route(prob,cov)
    return label,prob,cov,{'urgent':0,'priority_review':1,'routine_review':2}[priority],reason
