CREATE TABLE purge_receipts (
 ns TEXT NOT NULL, request_id TEXT NOT NULL, artifact TEXT NOT NULL, selector TEXT NOT NULL,
 phase TEXT NOT NULL CHECK(phase IN ('INTENT','ERASED')), recorded_at TEXT NOT NULL,
 actor TEXT NOT NULL,
 PRIMARY KEY(ns,request_id,artifact,selector,phase),
 FOREIGN KEY(ns,request_id) REFERENCES deletion_requests(ns,id),
 FOREIGN KEY(ns,actor) REFERENCES principals(ns,id)
);
CREATE INDEX purge_receipts_by_selector ON purge_receipts(ns,artifact,selector);
