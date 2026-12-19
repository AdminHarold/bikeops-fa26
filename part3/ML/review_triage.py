"""Prioritize human maintenance review using the existing fitted text model.
Run from any directory. Only the project's own verified model is loaded.
The case set is a constructed stress test, not an independent field test.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

ROOT = Path(__file__).resolve().parents[1]
VERSION = 'review_triage_v1'
SAFETY_LIMIT = 0.5
UNCERTAIN_LIMIT = 0.4
MIN_COVERAGE = 0.5


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def route(score, coverage):
    if not math.isfinite(score) or not math.isfinite(coverage):
        raise ValueError('Nonfinite score or coverage')
    if not (0 <= score <= 1 and 0 <= coverage <= 1):
        raise ValueError('Score and coverage must be in [0, 1]')
    reasons = []
    if score >= SAFETY_LIMIT:
        reasons.append('safety_score')
    elif score >= UNCERTAIN_LIMIT:
        reasons.append('borderline_score')
    if coverage < MIN_COVERAGE:
        reasons.append('low_vocabulary_coverage')
    priority = 'urgent' if score >= SAFETY_LIMIT else (
        'priority_review' if reasons else 'routine_review')
    return priority, ';'.join(reasons) or 'routine_score_and_coverage'


def coverage_for(word, text):
    # The fitted word vectorizer includes bigrams; count unigram occurrences only.
    terms = [term for term in word.build_analyzer()(text)
             if ' ' not in term and term not in ENGLISH_STOP_WORDS]
    return sum(term in word.vocabulary_ for term in terms) / len(terms) if terms else 0.0


def score_rows(model, rows):
    word = dict(model.named_steps['features'].transformer_list)['word']
    scores = model.predict_proba(rows.text.tolist())[:, list(model.classes_).index('safety')]
    result = rows.copy()
    result['safety_score'] = scores
    result['word_coverage'] = [coverage_for(word, text) for text in rows.text]
    # Baseline uses the actual fitted classifier's tie convention.
    result['baseline_flag'] = model.predict(rows.text.tolist()) == 'safety'
    decisions = [route(p, c) for p, c in zip(scores, result.word_coverage)]
    result['priority'] = [x[0] for x in decisions]
    result['reason'] = [x[1] for x in decisions]
    result['review_required'] = True
    result['policy_version'] = VERSION
    return result


def measure(rows):
    known = rows[rows.label.isin(['routine', 'safety'])]
    positives = known.label == 'safety'
    negatives = known.label == 'routine'
    result = {'known_cases': len(known), 'safety_cases': int(positives.sum()),
              'routine_cases': int(negatives.sum()), 'unknown_cases': int((rows.label == 'unknown').sum())}
    for name, flags in [('baseline', known.baseline_flag),
                        ('review_gate', known.priority != 'routine_review')]:
        tp = int((flags & positives).sum())
        fp = int((flags & negatives).sum())
        fn = int((~flags & positives).sum())
        tn = int((~flags & negatives).sum())
        result[name] = dict(tp=tp, fp=fp, fn=fn, tn=tn, priority_count=tp+fp,
                            safety_recall=tp/(tp+fn), routine_escalation_rate=fp/(fp+tn))
    unknown = rows[rows.label == 'unknown']
    result['unknown_prioritized'] = int((unknown.priority != 'routine_review').sum())
    result['unknown_baseline_flagged'] = int(unknown.baseline_flag.sum())
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', type=Path, default=ROOT/'Evidence'/'Review_Triage')
    args = parser.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    evidence = ROOT/'Evidence'/'Analytics'
    model_path = evidence/'maintenance_model.joblib'
    source = ROOT/'Data_Lake'/'raw'/'synthetic_maintenance'/'ticket_501.txt'
    fixture = ROOT/'ML'/'synthetic_notes.csv'
    cases_path = ROOT/'ML'/'triage_cases.csv'
    meta = json.loads((evidence/'metrics.json').read_text())
    record = pd.read_csv(evidence/'note_prediction.csv', dtype=str).iloc[0]
    if digest(model_path) != record.model_sha256 or digest(source) != record.source_sha256:
        raise ValueError('Model or attachment checksum mismatch')
    if digest(fixture) != meta['training_fixture_sha256'] or meta['sklearn'] != sklearn.__version__:
        raise ValueError('Training fixture or scikit-learn version mismatch')
    if record.model_version != meta['model_version']:
        raise ValueError('Model version mismatch')
    model = joblib.load(model_path)
    cases = pd.read_csv(cases_path, keep_default_na=False)
    notes = pd.read_csv(fixture)
    assert cases.case_id.is_unique and cases.text.str.lower().is_unique
    assert set(cases.label) == {'safety', 'routine', 'unknown'}
    assert set(cases.text.str.lower()).isdisjoint(notes.text.str.lower())
    scored = score_rows(model, cases)
    # Replay the separately downloaded Azure model locally; this is not a new cloud job.
    cloud = ROOT/'Evidence'/'Verified_Cloud_Results'
    cloud_model_path = cloud/'maintenance_model.joblib'
    cloud_record = pd.read_csv(cloud/'note_prediction.csv', dtype=str).iloc[0]
    cloud_meta = json.loads((cloud/'metrics.json').read_text())
    if (digest(cloud_model_path) != cloud_record.model_sha256 or
            cloud_record.source_sha256 != record.source_sha256 or
            cloud_record.model_version != record.model_version or
            cloud_meta['training_fixture_sha256'] != meta['training_fixture_sha256'] or
            cloud_meta['sklearn'] != sklearn.__version__):
        raise ValueError('Cloud artifact provenance mismatch')
    cloud_scored = score_rows(joblib.load(cloud_model_path), cases)
    pd.testing.assert_frame_equal(scored, cloud_scored, check_exact=False, rtol=1e-7, atol=1e-9)
    heldout = notes[notes.split == 'test'].rename(columns={'note_id':'case_id'}).copy()
    heldout['scenario'] = 'original_heldout'
    heldout = score_rows(model, heldout[['case_id','label','scenario','text']])
    part2_text = next(line.split(':',1)[1].strip() for line in source.read_text().splitlines()
                      if line.startswith('Observed problem:'))
    note = score_rows(model, pd.DataFrame([{'case_id':'attachment_601','label':'unknown',
                       'scenario':'part2_attachment','text':part2_text}]))
    row = note.iloc[0]
    assert abs(float(row.safety_score)-float(record.safety_score)) < 1e-7
    assert record.predicted_label == str(model.predict([part2_text])[0])
    note['attachment_id'] = int(record.attachment_id)
    note['ticket_id'] = int(meta['part2_note']['ticket_id'])
    note['source_sha256'] = record.source_sha256
    note['model_sha256'] = record.model_sha256
    note['model_version'] = record.model_version
    # Queue artifact: priority first, then score descending, deterministic ID tie break.
    queue = scored.assign(rank=scored.priority.map({'urgent':0,'priority_review':1,'routine_review':2}))
    queue = queue.sort_values(['rank','safety_score','case_id'], ascending=[True,False,True]).drop(columns='rank')
    scored.to_csv(out/'challenge_predictions.csv',index=False)
    queue.to_csv(out/'challenge_review_queue.csv',index=False)
    heldout.to_csv(out/'heldout_review.csv',index=False)
    note.to_csv(out/'attachment_601_review.csv',index=False)
    result = {'policy_version':VERSION,'model_version':record.model_version,'model_sha256':record.model_sha256,
              'source_sha256':record.source_sha256,'cloud_model_sha256':cloud_record.model_sha256,
              'cloud_artifact_local_replay_matches':True,'challenge_sha256':digest(cases_path),
              'training_fixture_sha256':digest(fixture),'sklearn':sklearn.__version__,
              'thresholds':{'urgent_score':SAFETY_LIMIT,'borderline_score':UNCERTAIN_LIMIT,'min_coverage':MIN_COVERAGE},
              'challenge':measure(scored),'original_heldout':measure(heldout),
              'attachment_601':{'safety_score':float(row.safety_score),'word_coverage':float(row.word_coverage),
                                'priority':row.priority,'reason':row.reason,'review_required':True}}
    (out/'triage_metrics.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))
    print('Review policy evaluation completed.')
    # Join with the already deployed prediction by its complete provenance key.
    # The SQL is a read-only audit, not a second database or a schema migration.
    for value in (record.model_sha256, record.source_sha256):
        assert len(value) == 64 and all(c in '0123456789abcdef' for c in value)
    assert record.model_version == 'maintenance_tfidf_lr_v1'
    sql = f"""BEGIN READ ONLY;
SET LOCAL search_path = bikeshare, public;
SELECT p.attachment_id, a.ticket_id, p.model_version, p.safety_score, p.review_status,
       '{row.priority}' AS suggested_queue, {float(row.word_coverage):.8f} AS word_coverage,
       '{VERSION}' AS policy_version
FROM maintenance_note_prediction p JOIN ticket_attachment a USING (attachment_id)
WHERE p.attachment_id = {int(record.attachment_id)}
  AND p.model_version = '{record.model_version}'
  AND p.source_sha256 = '{record.source_sha256}'
  AND a.checksum = p.source_sha256
  AND p.model_sha256 = '{record.model_sha256}';
ROLLBACK;
"""
    (out/'attachment_601_db_audit.sql').write_text(sql)

if __name__ == '__main__':
    main()
