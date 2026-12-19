"""Run only against the disposable PostgreSQL database created by RUN_PART4.sh."""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError

from app.service import Conflict, Service

BRAKE = 'The brake lever is loose and the rear wheel will not stop.'
BASKET = 'The basket decal has a small cosmetic scratch; basket is secure.'
RATIONALE = 'Synthetic inspection confirms that braking does not stop the wheel.'


def run():
    url = os.environ['P4_CONCURRENCY_URL']
    if not url.startswith('postgresql+psycopg://'):
        raise RuntimeError('PostgreSQL is required')
    services = [Service(url), Service(url)]
    backend_ids = [set(), set()]
    for index, service in enumerate(services):
        with service.engine.connect() as conn:
            assert conn.scalar(text('SELECT current_database()')) == 'bikes_concurrency'
            conn.execute(text('SET statement_timeout = 30000'))
            conn.commit()
        def capture_pid(conn, cursor, statement, parameters, context, executemany, index=index):
            if 'pg_advisory_xact_lock(2433004)' in statement:
                backend_ids[index].add(conn.connection.driver_connection.info.backend_pid)
        event.listen(service.engine, 'before_cursor_execute', capture_pid)
    s, other = services

    def race(left, right):
        barrier = threading.Barrier(2, timeout=20)
        def invoke(fn):
            barrier.wait()
            try:
                return fn()
            except Conflict:
                return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(invoke, fn) for fn in (left, right)]
            return [job.result(timeout=60) for job in jobs]

    def scalar(sql):
        with s.engine.connect() as conn:
            return conn.scalar(text(sql))

    def queue(attachment):
        return next(q for q in s.snapshot()['queue'] if q['attachment_id'] == attachment)

    def check_invariants():
        with s.engine.connect() as conn:
            conn.execute(text('SELECT bikeshare.p4_assert_invariants()'))

    def rejected(label, sql, message):
        try:
            with s.engine.begin() as conn:
                conn.execute(text(sql))
        except DBAPIError as exc:
            assert exc.orig.sqlstate == '23514', (label, exc.orig.sqlstate)
            assert message in str(exc.orig), (label, str(exc.orig))
        else:
            raise AssertionError(f'{label}: invalid transaction committed')
        check_invariants()
        print(f'[PASS] {label}', flush=True)

    try:
        assert scalar('SELECT count(*) FROM p4_model') == 0
        race(s.bootstrap, other.bootstrap)
        assert scalar('SELECT count(*) FROM p4_model') == 1
        assert scalar('SELECT count(*) FROM p4_note') == 1
        print('[PASS] Concurrent bootstrap across independent services')

        # Hold the same advisory lock on an independent SQL connection, then observe
        # PostgreSQL itself report a blocked lock acquisition before allowing progress.
        with s.engine.begin() as holder, ThreadPoolExecutor(max_workers=1) as pool:
            holder.execute(text('SELECT pg_advisory_xact_lock(2433004)'))
            job = pool.submit(other.ingest, 'pg-wait-0001', 501, BASKET)
            try:
                deadline = time.monotonic() + 15
                with s.engine.connect() as observer:
                    while time.monotonic() < deadline:
                        blocked = observer.scalar(text("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND classid=0 AND objid=2433004 AND objsubid=1 AND NOT granted AND database=(SELECT oid FROM pg_database WHERE datname=current_database())"))
                        if blocked:
                            break
                        time.sleep(.05)
                    else:
                        raise AssertionError('No PostgreSQL advisory lock waiter observed')
                assert not job.done()
            finally:
                holder.commit()
            pending = job.result(timeout=30)['attachment_id']
        print('[PASS] PostgreSQL reports an actual blocked advisory lock waiter')

        results = race(lambda: s.ingest('pg-same-0001', 501, BRAKE),
                       lambda: other.ingest('pg-same-0001', 501, BRAKE))
        assert all(isinstance(x, dict) for x in results)
        assert sum(not x['replayed'] for x in results) == 1
        assert results[0]['attachment_id'] == results[1]['attachment_id']
        a = results[0]['attachment_id']
        assert scalar('SELECT count(*) FROM p4_note') == 3
        print('[PASS] Concurrent duplicate intake creates exactly one attachment')

        results = race(lambda: s.ingest('pg-same-0001', 501, BASKET),
                       lambda: other.ingest('pg-same-0001', 501, BRAKE))
        assert results.count('conflict') == 1
        assert next(x for x in results if isinstance(x, dict))['replayed']
        assert scalar('SELECT count(*) FROM p4_note') == 3
        print('[PASS] Concurrent conflicting request-key reuse is rejected')

        p = queue(a)['current_prediction_id']
        old = queue(pending)['current_prediction_id']
        results = race(lambda: s.review(a, p, 401, 'safety', RATIONALE),
                       lambda: other.review(a, p, 401, 'safety', RATIONALE))
        assert sum(not x['replayed'] for x in results) == 1
        assert scalar('SELECT count(*) FROM p4_review') == 1
        print('[PASS] Concurrent review retry creates exactly one decision')

        results = race(s.retrain, other.retrain)
        assert sorted(x['result'] for x in results) == ['promoted', 'unchanged']
        assert scalar('SELECT count(*) FROM p4_model') == 2
        assert scalar("SELECT count(*) FROM p4_model WHERE state='active'") == 1
        assert queue(pending)['current_prediction_id'] != old
        check_invariants()
        print('[PASS] Concurrent trainers publish one model and atomically rescore')

        try:
            other.review(pending, old, 401, 'routine', 'Stale synthetic observation')
        except Conflict:
            print('[PASS] Stale review rejected after cross-connection promotion')
        else:
            raise AssertionError('Stale review accepted')
        assert backend_ids[0] and backend_ids[1] and backend_ids[0].isdisjoint(backend_ids[1])
        print('[PASS] Distinct physical PostgreSQL backends used')

        rejected('Deleting a pending note', f'DELETE FROM p4_note WHERE attachment_id={pending}', 'history cannot be deleted')
        rejected('Deleting a retired model', "DELETE FROM p4_model WHERE state='retired'", 'history cannot be deleted')
        rejected('Retiring the only active model', "UPDATE p4_model SET state='retired' WHERE state='active'", 'exactly one active model')
        rejected('Marking a note reviewed without review row', f'UPDATE p4_note SET reviewed=true WHERE attachment_id={pending}', 'current note/review/model invariant')
        rejected('Incomplete current prediction', f'UPDATE p4_note SET current_prediction_id=NULL, coverage=NULL, priority_rank=NULL, reason=NULL WHERE attachment_id={pending}', 'current note/review/model invariant')
        rejected('Repointing to a retired-model prediction', f'UPDATE p4_note SET current_prediction_id={old} WHERE attachment_id={pending}', 'current note/review/model invariant')
        rejected('Changing registered attachment metadata', f"UPDATE ticket_attachment SET object_uri='db://tampered' WHERE attachment_id={pending}", 'Registered attachment is immutable')
        rejected('Changing a historical prediction score', f'UPDATE maintenance_note_prediction SET safety_score=0 WHERE prediction_id={old}', 'Registered prediction history is immutable')
        rejected('Deleting a historical prediction', f'DELETE FROM maintenance_note_prediction WHERE prediction_id={old}', 'Registered prediction history is immutable')
        current = queue(pending)['current_prediction_id']
        rejected('Review row without matching final state', f"INSERT INTO p4_review(attachment_id,prediction_id,technician_id,label,rationale) VALUES({pending},{current},401,'routine','Incomplete transaction')", 'current note/review/model invariant')
        rejected('Prediction status without human decision', f"UPDATE maintenance_note_prediction SET review_status='confirmed',reviewer_id=401,reviewed_at=clock_timestamp() WHERE prediction_id={current}", 'current note/review/model invariant')
        rejected('Truncating audit history', 'TRUNCATE p4_review', 'history cannot be truncated')
        assert scalar('SELECT count(*) FROM p4_review') == 1
        assert scalar('SELECT count(*) FROM p4_note') == 3
        assert scalar('SELECT count(*) FROM p4_model') == 2
        check_invariants()
        print('ALL POSTGRESQL CONCURRENCY AND INVARIANT CHECKS PASSED')
    finally:
        for service in services:
            service.engine.dispose()


if __name__ == '__main__':
    run()
