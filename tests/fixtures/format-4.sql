PRAGMA application_id=1264209990;
PRAGMA user_version=4;
BEGIN TRANSACTION;
CREATE TABLE event(
        seq INTEGER PRIMARY KEY CHECK(seq > 0), time TEXT NOT NULL, actor TEXT NOT NULL, operation TEXT NOT NULL,
        reason TEXT NOT NULL, subjects INTEGER NOT NULL, content TEXT NOT NULL, previous TEXT, digest TEXT NOT NULL UNIQUE);
INSERT INTO "event" VALUES(1,'2027-07-01T00:00:00Z','tester','init','Created by 0.1.0.dev0',0,'4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945',NULL,'298f0fa28a28641e31ed6e3a8573233844a1f5c3fb01f803e8ef968e2f072d56');
INSERT INTO "event" VALUES(2,'2027-07-01T00:00:00Z','tester','seed','',3,'86fa80014890963176935e140a322b673f0dfa8ec1d824e5776457b513f0ddcd','298f0fa28a28641e31ed6e3a8573233844a1f5c3fb01f803e8ef968e2f072d56','e68dc2962133998a03a6f7ea5d41d648dc289acf067c89abd8a142da9893a982');
CREATE TABLE head(id TEXT PRIMARY KEY REFERENCES identity(id), kind TEXT NOT NULL, rev INTEGER NOT NULL) WITHOUT ROWID;
INSERT INTO "head" VALUES('claim:retention','claim',1);
INSERT INTO "head" VALUES('occ:help-en','occurrence',1);
INSERT INTO "head" VALUES('source:help','source',1);
CREATE TABLE identity(
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, event INTEGER NOT NULL REFERENCES event(seq) DEFERRABLE INITIALLY DEFERRED
    ) WITHOUT ROWID;
INSERT INTO "identity" VALUES('claim:retention','claim',2);
INSERT INTO "identity" VALUES('occ:help-en','occurrence',2);
INSERT INTO "identity" VALUES('source:help','source',2);
CREATE TABLE lookup(
        id TEXT NOT NULL, rev INTEGER NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
        FOREIGN KEY(id, rev) REFERENCES revision(id, rev));
INSERT INTO "lookup" VALUES('occ:help-en',1,'path','source:help guide.md');
INSERT INTO "lookup" VALUES('occ:help-en',1,'unsettled','unresolved');
INSERT INTO "lookup" VALUES('claim:retention',1,'subject','retention.days');
INSERT INTO "lookup" VALUES('claim:retention',1,'disposition','checkable');
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
INSERT INTO "meta" VALUES('project','sample-help');
CREATE TABLE reference(
        id TEXT NOT NULL, rev INTEGER NOT NULL, role TEXT NOT NULL, target TEXT NOT NULL, target_rev INTEGER,
        FOREIGN KEY(id, rev) REFERENCES revision(id, rev));
INSERT INTO "reference" VALUES('occ:help-en',1,'claim','claim:retention',1);
INSERT INTO "reference" VALUES('occ:help-en',1,'source','source:help',NULL);
CREATE TABLE revision(
        id TEXT NOT NULL REFERENCES identity(id), rev INTEGER NOT NULL CHECK(rev > 0),
        event INTEGER NOT NULL REFERENCES event(seq) DEFERRABLE INITIALLY DEFERRED,
        digest TEXT NOT NULL, body TEXT NOT NULL, UNIQUE(id, rev));
INSERT INTO "revision" VALUES('source:help',1,2,'f4daed4da0105b9791d8eb08ebd63ff76fa93870bb0e4b79026773cc043a8f1c','{"approval":"unstated","connector":"files","id":"source:help","kind":"source","languages":[],"name":"help","owner":null,"project":"sample-help","readers":[],"rev":1,"revision_policy":"latest","role":"publication","schema":1,"scope":{"dims":{},"effective_from":null,"effective_to":null}}');
INSERT INTO "revision" VALUES('claim:retention',1,2,'b7e36f4f3d50e8a46642f8ad76d7fdef09465f09bebc3da6e9375db7f356a510','{"conditions":[],"context":[],"disposition":"checkable","exceptions":[],"extra":null,"id":"claim:retention","kind":"claim","language":"en","lineage":[],"modality":"is","order":null,"origin":null,"parent":null,"polarity":"positive","predicate":{"operator":"eq","subject":"retention.days","unit":"day","value":30},"project":"sample-help","quantifier":null,"rev":1,"schema":1,"scope":{"dims":{},"effective_from":null,"effective_to":null},"text":"Retention is 30 days."}');
INSERT INTO "revision" VALUES('occ:help-en',1,2,'b6036132aa0b61ba6130615334279ce99c9438e5070569163505de10b4318080','{"claim":"claim:retention@1","copy_of":null,"edition":null,"ended":null,"id":"occ:help-en","kind":"occurrence","language":"en","locator":{"end_byte":null,"end_line":2,"heading":[],"page":null,"path":null,"pointer":null,"start_byte":null,"start_line":2},"method":"manual","origin":null,"page":null,"path":"guide.md","project":"sample-help","quote_digest":null,"rev":1,"schema":1,"snapshot":null,"source":"source:help","state":"current","status":"unresolved","translation_of":null}');
CREATE TABLE run(
        id TEXT PRIMARY KEY, operation TEXT NOT NULL, input_digest TEXT NOT NULL, engine TEXT NOT NULL, status TEXT NOT NULL,
        attempt INTEGER NOT NULL, cursor INTEGER NOT NULL, predecessor TEXT REFERENCES run(id), owner TEXT,
        lease_until TEXT, started_at TEXT NOT NULL, finished_at TEXT, stats TEXT NOT NULL, diagnostics TEXT NOT NULL
    , number INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID;
INSERT INTO "run" VALUES('run:old','import','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','0.1.0.dev0','completed',1,5,NULL,NULL,NULL,'2027-07-01T00:00:00Z','2027-07-01T00:00:01Z','{}','[]',1);
CREATE TABLE stage(
        run TEXT NOT NULL REFERENCES run(id), ordinal INTEGER NOT NULL, id TEXT NOT NULL, rev INTEGER NOT NULL,
        kind TEXT NOT NULL, digest TEXT NOT NULL, body TEXT NOT NULL, origin TEXT,
        PRIMARY KEY(run, ordinal), UNIQUE(run, id, rev));
CREATE TABLE stage_reference(
        run TEXT NOT NULL REFERENCES run(id), id TEXT NOT NULL, rev INTEGER NOT NULL, role TEXT NOT NULL,
        target TEXT NOT NULL, target_rev INTEGER);
CREATE INDEX revision_event ON revision(event);
CREATE INDEX head_kind ON head(kind, id);
CREATE INDEX reference_target ON reference(target, role);
CREATE INDEX reference_owner ON reference(id, rev);
CREATE INDEX run_operation ON run(operation, status);
CREATE TRIGGER event_update BEFORE UPDATE ON event BEGIN SELECT RAISE(ABORT, 'event is append only'); END;
CREATE TRIGGER event_delete BEFORE DELETE ON event BEGIN SELECT RAISE(ABORT, 'event is append only'); END;
CREATE TRIGGER identity_update BEFORE UPDATE ON identity BEGIN SELECT RAISE(ABORT, 'identity is append only'); END;
CREATE TRIGGER identity_delete BEFORE DELETE ON identity BEGIN SELECT RAISE(ABORT, 'identity is append only'); END;
CREATE TRIGGER revision_update BEFORE UPDATE ON revision BEGIN SELECT RAISE(ABORT, 'revision is append only'); END;
CREATE TRIGGER revision_delete BEFORE DELETE ON revision BEGIN SELECT RAISE(ABORT, 'revision is append only'); END;
CREATE INDEX stage_reference_run ON stage_reference(run);
CREATE INDEX lookup_value ON lookup(field, value);
CREATE INDEX lookup_owner ON lookup(id, rev);
COMMIT;
