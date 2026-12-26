-- Registrations made before this migration have no recorded support policy.
-- Do not retroactively make a claim about those experiments.
ALTER TABLE nifds.trial_registry ADD COLUMN support_policy jsonb,
    ADD COLUMN retired_at timestamptz;
UPDATE nifds.trial_registry SET retired_at=first_opened_at WHERE first_opened_at IS NOT NULL;

-- A fresh registration may run development diagnostics on the same dates.
-- It cannot claim a second independent read, even with a new run or split hash.
CREATE TABLE nifds.retired_periods (
    dataset_id uuid NOT NULL REFERENCES nifds.datasets(id),
    start_at timestamptz NOT NULL,
    end_at timestamptz NOT NULL CHECK(end_at>start_at),
    run_id uuid UNIQUE NOT NULL REFERENCES nifds.trial_registry(run_id),
    PRIMARY KEY(dataset_id,start_at,end_at)
);
INSERT INTO nifds.retired_periods
    SELECT r.dataset_id,(r.config#>>'{splits,final_test,start_at}')::timestamptz,
           (r.config#>>'{splits,final_test,end_at}')::timestamptz,r.id
    FROM nifds.research_runs r JOIN nifds.trial_registry t ON t.run_id=r.id
    WHERE t.retired_at IS NOT NULL;

CREATE FUNCTION nifds.lock_trial() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.first_opened_at IS NOT NULL OR NEW.retired_at IS NOT NULL OR
           jsonb_typeof(NEW.support_policy) IS DISTINCT FROM 'object' OR
           NOT (NEW.support_policy ?& ARRAY['days','clusters','paired_coverage']) THEN
            RAISE EXCEPTION 'Register support before any final access' USING ERRCODE='23514';
        END IF;
        RETURN NEW;
    END IF;
    IF TG_OP = 'UPDATE' AND OLD.support_policy IS NOT NULL AND OLD.first_opened_at IS NULL
       AND NEW.first_opened_at IS NOT NULL
       AND (to_jsonb(NEW) - 'first_opened_at') = (to_jsonb(OLD) - 'first_opened_at') THEN
        -- A period is spent as soon as a first read is recorded. No application
        -- role is granted this operation. Workers only perform diagnostics.
        INSERT INTO nifds.retired_periods
            SELECT dataset_id,(config#>>'{splits,final_test,start_at}')::timestamptz,
                   (config#>>'{splits,final_test,end_at}')::timestamptz,id
            FROM nifds.research_runs WHERE id=OLD.run_id;
        NEW.retired_at := NEW.first_opened_at;
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'Registration frozen. Use a new run and an unused final period.'
        USING ERRCODE='23514';
END
$$;
CREATE TRIGGER freeze_registered_trial BEFORE INSERT OR UPDATE OR DELETE ON nifds.trial_registry
    FOR EACH ROW EXECUTE FUNCTION nifds.lock_trial();
