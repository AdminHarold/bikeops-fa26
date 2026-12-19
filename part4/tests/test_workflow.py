import json, re, os, unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import select, func
from fastapi.testclient import TestClient
from app import ml
from app.main import create_app
from app.models import Attachment, Prediction, Note, Review, Model
from app.service import Conflict, Service
from tests.fixture import test_service

NOTE='The brake lever is loose and the rear wheel will not stop.'
SECOND='The basket decal has a small cosmetic scratch; basket is secure.'

class Tests(unittest.TestCase):
    def setUp(self): self.s=test_service()
    def tearDown(self): self.s.engine.dispose()
    def insert(self,key='demo-0000001',note=NOTE): return self.s.ingest(key,501,note)['attachment_id']
    def row(self,a): return next(q for q in self.s.snapshot()['queue'] if q['attachment_id']==a)
    def review(self,a,label='safety'): return self.s.review(a,self.row(a)['current_prediction_id'],401,label,'Synthetic inspection observation')
    def test_01_baseline_replay(self):
        q=self.row(601); self.assertAlmostEqual(q['safety_score'],.70596565,7); self.assertEqual(q['priority_rank'],0); self.assertEqual(self.s.retrain()['result'],'unchanged'); self.s.bootstrap(); self.assertEqual(len(self.s.snapshot()['queue']),1)
    def test_02_idempotency_and_collision(self):
        a=self.insert(); self.assertEqual(self.s.ingest('demo-0000001',501,NOTE),{'attachment_id':a,'replayed':True}); self.assertRaises(Conflict,self.s.ingest,'demo-0000001',501,SECOND); self.assertEqual(len(self.s.snapshot()['queue']),2)
    def test_03_invalid_input(self):
        for key,tid,body in [('short',501,NOTE),('demo-0000001',999,NOTE),('demo-0000001',501,' '),('demo-0000001',501,'a'*4001),('demo-0000001',501,'\x00')]: self.assertRaises(ValueError,self.s.ingest,key,tid,body)
        self.assertEqual(len(self.s.snapshot()['queue']),1)
    def test_04_review_training_rescore(self):
        a=self.insert(); b=self.insert('demo-0000002',SECOND); prev=self.row(b)['current_prediction_id']; self.assertEqual(self.s.retrain()['result'],'unchanged'); self.review(a); r=self.s.retrain(); self.assertEqual(r['result'],'promoted'); self.assertEqual(r['train_n'],33); self.assertEqual(r['test_n'],16); self.assertNotEqual(self.row(b)['current_prediction_id'],prev); self.assertEqual(self.row(b)['model_version'],r['version']); self.assertEqual(self.s.retrain()['result'],'unchanged'); self.assertRaises(Conflict,self.s.review,b,prev,401,'routine','stale'); self.assertEqual(len(self.s.snapshot()['reviews']),1)
    def test_05_review_replay(self):
        a=self.insert(); p=self.row(a)['current_prediction_id']; self.assertRaises(ValueError,self.s.review,a,p,999,'safety','invalid user'); self.assertFalse(self.s.review(a,p,401,'safety','inspection')['replayed']); self.assertTrue(self.s.review(a,p,401,'safety','inspection')['replayed']); self.assertRaises(Conflict,self.s.review,a,p,401,'routine','changed'); self.assertEqual(len(self.s.snapshot()['reviews']),1)
    def test_06_reject_candidate(self):
        a=self.insert(); self.review(a); before=self.row(601)['current_prediction_id'];
        with patch('app.ml.gate',return_value=False): result=self.s.retrain()
        self.assertEqual(result['result'],'rejected'); self.assertEqual(self.row(601)['current_prediction_id'],before); self.assertEqual(len([m for m in self.s.snapshot()['models'] if m['state']=='active']),1); self.assertEqual(self.s.retrain()['result'],'retained_incumbent')
    def test_07_atomic_ingest_failure(self):
        with patch.object(self.s,'score_note',side_effect=RuntimeError('injected')):
            self.assertRaises(RuntimeError,self.insert)
        with self.s.sessions() as s: self.assertEqual(s.scalar(select(func.count()).select_from(Attachment)),1)
        self.assertEqual(len(self.s.snapshot()['queue']),1)
    def test_08_atomic_promotion_failure(self):
        self.review(self.insert());
        with patch.object(self.s,'score_note',side_effect=RuntimeError('injected')): self.assertRaises(RuntimeError,self.s.retrain)
        self.assertEqual(len(self.s.snapshot()['models']),1); self.assertEqual(self.s.snapshot()['models'][0]['state'],'active'); self.assertEqual(self.s.retrain()['result'],'promoted')
    def test_09_leakage_duplicate_conflict(self):
        _,orig,holdout=ml.fixture(); fp,train,test,counts=ml.training_rows([(holdout[0][0],'safety'),(orig[0][0],'routine'),(NOTE,'safety'),(NOTE.upper(),'safety'),(SECOND,'routine'),(SECOND.upper(),'safety')]); self.assertEqual(len(train),33); self.assertEqual(len(test),16); self.assertEqual(counts['conflicts_excluded'],1); self.assertEqual(len(set(ml.norm(t) for t,_ in train)&set(ml.norm(t) for t,_ in test)),0)
    def test_10_hash_checks(self):
        version,fp,artifact,metrics=ml.baseline(); self.assertRaises(ValueError,ml.load,artifact+b'x',ml.digest(artifact)); self.assertEqual(metrics['safety_recall'],1)
    def test_11_api_contract(self):
        with TestClient(create_app(self.s,interval=0)) as c:
            html=c.get('/').text; token=re.search("const token='([^']+)'",html)[1]; h={'X-Session-Token':token}; body={'request_key':'demo-0000001','ticket_id':501,'observed_text':'<script>not a real fault</script>'}
            self.assertEqual(c.post('/api/notes',json=body).status_code,403); self.assertEqual(c.post('/api/notes',headers=h,json=body).status_code,200); self.assertEqual(c.post('/api/notes',headers=h,json={**body,'observed_text':SECOND}).status_code,409); self.assertEqual(c.get('/api/state').json()['backend'],'SQLite test fixture')
    def test_12_concurrent_retry(self):
        with ThreadPoolExecutor(4) as pool: out=list(pool.map(lambda _:self.s.ingest('same-key-0001',501,NOTE),range(8)))
        self.assertEqual(len({x['attachment_id'] for x in out}),1); self.assertEqual(sum(not x['replayed'] for x in out),1)
    def test_13_queue_bound_and_model_hash(self):
        a=self.insert(); self.review(a); self.s.retrain(); self.assertEqual(sum(m['state']=='active' for m in self.s.snapshot()['models']),1)
        with self.s.sessions() as s:
            for m in s.scalars(select(Model)): self.assertEqual(ml.digest(m.artifact),m.artifact_hash)
            for n in s.scalars(select(Note)): self.assertEqual(ml.digest(n.payload),s.get(Attachment,n.attachment_id).checksum)
    def test_14_revert_conflicting_labels(self):
        a=self.insert(); self.review(a); self.assertEqual(self.s.retrain()['result'],'promoted'); b=self.insert('demo-0000002',NOTE); self.review(b,'routine'); self.assertEqual(self.s.retrain()['result'],'reactivated'); self.assertEqual(next(m['train_n'] for m in self.s.snapshot()['models'] if m['state']=='active'),32)

if __name__=='__main__': unittest.main(verbosity=2)
