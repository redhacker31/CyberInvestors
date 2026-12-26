-- Only the bundled synthetic source has local rights. Re-seeding never renews them.
INSERT INTO nifds.sources(id,name,kind,config_version)
VALUES ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Offline sample','FIXTURE','2')
ON CONFLICT(id) DO NOTHING;

INSERT INTO nifds.source_grants(id,source_id,purpose,valid_from,expires_at,evidence_ref)
SELECT gen_random_uuid(),id,purpose,'2026-01-01T00:00:00Z','infinity','bundled synthetic v2'
FROM nifds.sources CROSS JOIN unnest(ARRAY['INGEST','STORE','TRAIN','DISPLAY','EXPORT']) purpose
WHERE id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa' AND kind='FIXTURE'
AND name='Offline sample' AND config_version='2'
ON CONFLICT DO NOTHING;

CREATE INDEX event_order_idx ON nifds.event_clusters(first_available_at DESC,id DESC);
CREATE INDEX model_eval_order_idx ON nifds.model_evaluations(model_id,evaluated_at DESC,id DESC);
