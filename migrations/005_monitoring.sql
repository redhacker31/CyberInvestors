CREATE TABLE nifds.worker_health (
 singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton), last_seen timestamptz NOT NULL
);
INSERT INTO nifds.worker_health VALUES(true,'2000-01-01T00:00Z');
CREATE TRIGGER change_members AFTER INSERT OR UPDATE OR DELETE ON nifds.universe_history
 FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('context');
CREATE TRIGGER change_source AFTER UPDATE ON nifds.sources
 FOR EACH STATEMENT EXECUTE FUNCTION nifds.dirty('health');
