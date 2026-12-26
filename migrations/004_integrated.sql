-- Existing issues and migrations are immutable. New accounts retain all old journals.
CREATE TABLE nifds.synthetic_sources (
 dataset_id uuid PRIMARY KEY REFERENCES nifds.datasets, candles text NOT NULL, events jsonb NOT NULL
);
ALTER TABLE nifds.research_runs ADD COLUMN progress_fraction double precision NOT NULL DEFAULT 0
 CHECK (progress_fraction BETWEEN 0 AND 1);
CREATE TABLE nifds.results (
 run_id uuid PRIMARY KEY REFERENCES nifds.research_runs, manifest jsonb NOT NULL,
 metrics jsonb NOT NULL, bundles jsonb NOT NULL
);
CREATE TABLE nifds.replay (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), account_id uuid NOT NULL REFERENCES nifds.paper_accounts,
 state jsonb NOT NULL
);
CREATE UNIQUE INDEX one_immediate_fill ON nifds.paper_fills(order_id) WHERE liquidity='TAKER';
CREATE INDEX journal_by_fill ON nifds.paper_ledger(fill_id);
CREATE INDEX idempotency_expiry ON nifds.idempotency_records(expires_at);

-- A coalescing outbox. Serialize concurrent writers per topic, including across commits.
CREATE TABLE nifds.stream_versions (topic text PRIMARY KEY, revision bigint NOT NULL);
INSERT INTO nifds.stream_versions SELECT unnest(ARRAY['forecast','context','health','paper']),0;
CREATE FUNCTION nifds.dirty() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 UPDATE nifds.stream_versions SET revision=revision+1 WHERE topic=TG_ARGV[0];
 RETURN NULL;
END $$;
CREATE TRIGGER change_paper AFTER UPDATE OR INSERT ON nifds.replay FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('paper');
CREATE TRIGGER change_issue AFTER INSERT ON nifds.issue_documents FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('forecast');
CREATE TRIGGER change_models AFTER INSERT OR UPDATE ON nifds.model_versions FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('health');
CREATE TRIGGER change_bars AFTER INSERT OR UPDATE OR DELETE ON nifds.market_bars FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('context');
CREATE TRIGGER change_events AFTER INSERT ON nifds.event_links FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('context');
CREATE TRIGGER change_rights AFTER INSERT OR UPDATE OR DELETE ON nifds.source_grants FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('health');

-- The API login cannot update model rows directly. Only switch compatible, validated versions.
CREATE FUNCTION nifds.review(candidate uuid, expected bigint, champion uuid, evaluation uuid, actor uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE m nifds.model_versions%ROWTYPE; current_model nifds.model_versions%ROWTYPE;
BEGIN
 IF NOT EXISTS(SELECT 1 FROM nifds.principals WHERE id=actor AND active AND 'owner'=ANY(roles)) THEN RETURN false; END IF;
 PERFORM pg_advisory_xact_lock(942819);
 SELECT * INTO m FROM nifds.model_versions WHERE id=candidate FOR UPDATE;
 IF NOT FOUND OR m.version<>expected OR m.reference_kind<>'CANDLE_CLOSE'
     OR m.status NOT IN ('VALIDATED','RETIRED') OR NOT m.horizons_minutes <@ ARRAY[5,15] THEN RETURN false; END IF;
 SELECT * INTO current_model FROM nifds.model_versions WHERE deployment_scope=m.deployment_scope AND status='CHAMPION' FOR UPDATE;
 IF current_model.id IS DISTINCT FROM champion OR (current_model.id IS NOT NULL AND
    (current_model.reference_kind<>m.reference_kind OR current_model.horizons_minutes<>m.horizons_minutes)) THEN RETURN false; END IF;
 IF NOT EXISTS(SELECT 1 FROM nifds.model_evaluations e JOIN nifds.research_runs r ON r.id=e.research_run_id
    JOIN nifds.results b ON b.run_id=r.id
    WHERE e.id=evaluation AND e.model_id=m.id AND e.dataset_id=r.dataset_id AND r.status='COMPLETED'
    AND r.id=m.trained_run_id AND e.outcome='PASS' AND e.purpose='FINAL_TEST'
    AND e.report_sha256=r.artifact_sha256 AND e.gate_results @> '{"approved":true,"compatible":true}'
    AND e.id=(SELECT id FROM nifds.model_evaluations WHERE model_id=m.id ORDER BY evaluated_at DESC,id DESC LIMIT 1))
 THEN RETURN false; END IF;
 UPDATE nifds.model_versions SET status='RETIRED',version=version+1 WHERE id=champion;
 UPDATE nifds.model_versions SET status='CHAMPION',version=version+1,promoted_at=now() WHERE id=candidate;
 RETURN true;
END $$;
REVOKE ALL ON FUNCTION nifds.review(uuid,bigint,uuid,uuid,uuid) FROM PUBLIC;
