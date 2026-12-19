import json,re,time
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import create_app
from tests.fixture import test_service
out=Path('evidence/fixture_api');out.mkdir(parents=True,exist_ok=True)
def save(name,value): (out/name).write_text(json.dumps(value,indent=2)+'\n')
with TestClient(create_app(test_service(),interval=.2)) as c:
    headers={'X-Session-Token':re.search("const token='([^']+)'",c.get('/').text)[1]}
    def state(): return c.get('/api/state').json()
    def post(path,body):
        r=c.post(path,json=body,headers=headers);r.raise_for_status();return r.json()
    initial=state();save('01_initial.json',initial)
    b={'request_key':'demo-brake-0001','ticket_id':501,'observed_text':'The brake lever is loose and the rear wheel will not stop.'}
    first=post('/api/notes',b); assert post('/api/notes',b)['replayed']; second=post('/api/notes',{**b,'request_key':'demo-basket-0001','observed_text':'The basket decal has a small cosmetic scratch; basket is secure.'})
    before=state();save('02_ingested.json',before);assert len(before['queue'])==3
    row=next(q for q in before['queue'] if q['attachment_id']==first['attachment_id']); old=next(q for q in before['queue'] if q['attachment_id']==second['attachment_id'])
    post('/api/reviews',{'attachment_id':row['attachment_id'],'prediction_id':row['current_prediction_id'],'technician_id':401,'label':'safety','rationale':'Synthetic inspection confirms that braking does not stop the wheel.'})
    for _ in range(100):
        final=state(); active=next(m for m in final['models'] if m['state']=='active')
        if active['train_n']==33: break
        time.sleep(.1)
    else: raise AssertionError('Automatic training failed')
    after=next(q for q in final['queue'] if q['attachment_id']==second['attachment_id']); assert after['current_prediction_id']!=old['current_prediction_id']; assert len(final['reviews'])==1 and len(final['queue'])==2
    save('03_retrained.json',final)
    summary={'backend':final['backend'],'before_train_n':32,'after_train_n':33,'heldout_n':active['test_n'],'balanced_accuracy':active['balanced_accuracy'],'safety_recall':active['safety_recall'],'old_pending_prediction':old['current_prediction_id'],'new_pending_prediction':after['current_prediction_id'],'active_model':active['version'],'review_count':1,'checks':['API intake','idempotency','review','automatic scheduler','promotion','pending rescore']}; save('summary.json',summary); print(json.dumps(summary,indent=2))
