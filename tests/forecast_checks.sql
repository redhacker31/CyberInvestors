BEGIN;
CREATE TEMP TABLE probe (LIKE nifds.forecasts INCLUDING CONSTRAINTS INCLUDING DEFAULTS);
DO $$
DECLARE t timestamptz := '2026-12-09T05:30:00Z';
BEGIN
INSERT INTO probe(id,instrument_id,model_id,snapshot_id,as_of,issued_at,reference_at,target_at,horizon_minutes,reference_kind,reference_price,status,p_up,p_down,p_flat,expected_return,q10,q50,q90,neutral_band,payload_sha256)
VALUES(gen_random_uuid(),gen_random_uuid(),gen_random_uuid(),gen_random_uuid(),t+interval '3 seconds',t+interval '5 seconds',t,t+interval '15 minutes',15,'CANDLE_CLOSE',1000,'VALID',0.62,0.15,0.23,0.0007,-0.0018,0.0008,0.0026,0.0005,repeat('a',64));
BEGIN
UPDATE probe SET target_at=NULL;
RAISE EXCEPTION 'null target accepted';
EXCEPTION WHEN check_violation THEN NULL;
END;
BEGIN
UPDATE probe SET p_up=0.9;
RAISE EXCEPTION 'bad probabilities accepted';
EXCEPTION WHEN check_violation THEN NULL;
END;
END $$;
ROLLBACK;
