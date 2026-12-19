import argparse, json, os, re, time
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright, expect
from tests.browser_runtime import browser_options

p=argparse.ArgumentParser(); p.add_argument('--url',default='http://127.0.0.1:8765'); p.add_argument('--out',type=Path,required=True); p.add_argument('--backend',choices=['PostgreSQL ODS','SQLite test fixture'],required=True); a=p.parse_args(); a.out.mkdir(parents=True,exist_ok=True)
base=a.url.rstrip('/')
def state():
    r=httpx.get(base+'/api/state',timeout=15); r.raise_for_status(); data=r.json(); assert data['backend']==a.backend; return data
def save(n,data): (a.out/n).write_text(json.dumps(data,indent=2)+'\n')
for _ in range(100):
    try: start=state(); break
    except httpx.HTTPError: time.sleep(.3)
else: raise RuntimeError('App not ready')
assert len(start['queue'])==1 and start['queue'][0]['attachment_id']==601 and not start['reviews']; assert next(m for m in start['models'] if m['state']=='active')['train_n']==32
with sync_playwright() as pw:
    browser=pw.chromium.launch(**browser_options())
    page=browser.new_page(viewport={'width':1440,'height':1050},device_scale_factor=1)
    errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(base); expect(page.locator('#backend')).to_contain_text(a.backend); page.locator('#queue').get_by_text('Attachment 601',exact=False).wait_for(); page.screenshot(path=a.out/'01_initial.png',full_page=True); save('01_initial.json',start); page.locator('#queue').screenshot(path=a.out/'01_queue.png')
    def intake(key,body):
        page.fill('#key',key); page.fill('#note',body)
        with page.expect_response(lambda r:r.url.endswith('/api/notes') and r.request.method=='POST') as e: page.locator('#intake button').first.click()
        r=e.value; assert r.status==200,r.text(); x=r.json(); page.locator('#queue').get_by_text(f"Attachment {x['attachment_id']}",exact=False).wait_for(); return x
    note='The brake lever is loose and the rear wheel will not stop.'; other='The basket decal has a small cosmetic scratch; basket is secure.'
    first=intake('demo-brake-0001',note); retry=intake('demo-brake-0001',note); assert first['attachment_id']==retry['attachment_id'] and retry['replayed']; second=intake('demo-basket-0001',other)
    before=state(); assert len(before['queue'])==3 and len(before['models'])==1; new=next(q for q in before['queue'] if q['attachment_id']==first['attachment_id']); old=next(q for q in before['queue'] if q['attachment_id']==second['attachment_id']); page.screenshot(path=a.out/'02_ingested.png',full_page=True); save('02_ingested.json',before); page.locator('#queue').screenshot(path=a.out/'02_queue.png')
    page.select_option('#case',f"{new['attachment_id']}:{new['current_prediction_id']}"); page.select_option('#label','safety'); page.fill('#reason','Synthetic inspection confirms that braking does not stop the wheel.')
    with page.expect_response(lambda r:r.url.endswith('/api/reviews') and r.request.method=='POST') as e: page.locator('#review button').click()
    assert e.value.status==200,e.value.text()
    # No manual training endpoint call: the scheduled worker must promote automatically.
    for _ in range(80):
        final=state(); active=next(m for m in final['models'] if m['state']=='active')
        if active['train_n']==33: break
        time.sleep(.25)
    else: raise AssertionError('Scheduled model promotion did not occur')
    assert len(final['reviews'])==1 and len(final['queue'])==2 and len(final['models'])==2
    after=next(q for q in final['queue'] if q['attachment_id']==second['attachment_id']); assert after['model_version']==active['version'] and after['current_prediction_id']!=old['current_prediction_id']
    assert active['balanced_accuracy']==1 and active['safety_recall']==1
    page.reload(); page.locator('#models').get_by_text(active['version']+' / active',exact=True).wait_for(); page.locator('#history').get_by_text('safety / confirmed',exact=True).wait_for(); page.screenshot(path=a.out/'03_retrained.png',full_page=True); save('03_retrained.json',final); page.locator('#models').screenshot(path=a.out/'03_registry.png'); page.locator('#history').screenshot(path=a.out/'03_history.png'); page.locator('#queue').screenshot(path=a.out/'03_queue.png')
    assert not errors,errors
    browser.close()
summary={'backend':a.backend,'checks':['baseline attachment 601 replay','browser intake','request replay without duplicate','second unreviewed note','technician decision','automatic scheduled retraining','new active registry version','pending note rescored','held-out gate','browser rendering without JS errors'],'before_train_n':32,'after_train_n':active['train_n'],'heldout_n':active['test_n'],'balanced_accuracy':active['balanced_accuracy'],'safety_recall':active['safety_recall'],'old_pending_prediction':old['current_prediction_id'],'new_pending_prediction':after['current_prediction_id'],'active_model':active['version'],'review_count':len(final['reviews'])}
save('summary.json',summary); print(json.dumps(summary,indent=2))
