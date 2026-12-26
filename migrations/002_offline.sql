-- Preserve the exact serialized issue, including synthetic evidence and assessment.
CREATE TABLE nifds.issue_documents (
    forecast_id uuid PRIMARY KEY REFERENCES nifds.forecasts(id),
    payload jsonb NOT NULL,
    CHECK (payload ? 'id' AND (payload->>'id')::uuid = forecast_id)
);
-- Longer horizons can be investigated but not promoted.
ALTER TABLE nifds.model_versions DROP CONSTRAINT model_versions_horizons_minutes_check;
ALTER TABLE nifds.model_versions ADD CONSTRAINT research_horizons CHECK (
    cardinality(horizons_minutes)>0 AND horizons_minutes <@ ARRAY[5,15,30,60]
    AND (status <> 'CHAMPION' OR horizons_minutes <@ ARRAY[5,15])
);
