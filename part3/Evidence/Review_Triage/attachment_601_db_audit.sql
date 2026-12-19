BEGIN READ ONLY;
SET LOCAL search_path = bikeshare, public;
SELECT p.attachment_id, a.ticket_id, p.model_version, p.safety_score, p.review_status,
       'urgent' AS suggested_queue, 0.85714286 AS word_coverage,
       'review_triage_v1' AS policy_version
FROM maintenance_note_prediction p JOIN ticket_attachment a USING (attachment_id)
WHERE p.attachment_id = 601
  AND p.model_version = 'maintenance_tfidf_lr_v1'
  AND p.source_sha256 = '0d96cc96bfc527833f564cfc0cd51dd2cd9bbccdd6217d96167276770af34292'
  AND a.checksum = p.source_sha256
  AND p.model_sha256 = 'd5b3161ca1922165367effc8ba460a08bd9ea241e4cbfd09a2614a6d8f2f60cc';
ROLLBACK;
