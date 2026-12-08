CREATE TABLE origin_links (
 ns TEXT NOT NULL, atom_id TEXT NOT NULL, repeats_atom TEXT NOT NULL, actor TEXT NOT NULL,
 recorded_seq INTEGER NOT NULL, PRIMARY KEY(ns,atom_id,repeats_atom),
 FOREIGN KEY(ns,atom_id) REFERENCES atoms(ns,id),
 FOREIGN KEY(ns,repeats_atom) REFERENCES atoms(ns,id),
 FOREIGN KEY(ns,actor) REFERENCES principals(ns,id), CHECK(atom_id<>repeats_atom)
);
CREATE INDEX origin_links_repeats ON origin_links(ns,repeats_atom);
CREATE TABLE consolidation_proposals (
 ns TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('C1','C2')),
 method_revision TEXT NOT NULL, scope TEXT NOT NULL, predicate TEXT NOT NULL,
 window_start TEXT NOT NULL, window_end TEXT NOT NULL, support_seq INTEGER NOT NULL,
 result_digest TEXT NOT NULL, statement TEXT, actor TEXT NOT NULL, recorded_at TEXT NOT NULL,
 PRIMARY KEY(ns,id), FOREIGN KEY(ns,actor) REFERENCES principals(ns,id),
 CHECK(window_start<window_end), CHECK((kind='C2')=(statement IS NOT NULL))
);
CREATE TABLE consolidation_supports (
 ns TEXT NOT NULL, proposal_id TEXT NOT NULL, atom_id TEXT NOT NULL, event_id TEXT NOT NULL,
 origin_group TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('SUPPORT','EXCEPTION','UNKNOWN','CONFLICT')),
 PRIMARY KEY(ns,proposal_id,atom_id),
 FOREIGN KEY(ns,proposal_id) REFERENCES consolidation_proposals(ns,id),
 FOREIGN KEY(ns,atom_id) REFERENCES atoms(ns,id),
 FOREIGN KEY(ns,event_id) REFERENCES events(ns,id)
);
CREATE INDEX consolidation_supports_atom ON consolidation_supports(ns,atom_id);
CREATE TABLE consolidation_reviews (
 ns TEXT NOT NULL, proposal_id TEXT NOT NULL,
 decision TEXT NOT NULL CHECK(decision IN ('APPROVED','REJECTED')),
 actor TEXT NOT NULL, recorded_at TEXT NOT NULL, reason TEXT NOT NULL,
 PRIMARY KEY(ns,proposal_id),
 FOREIGN KEY(ns,proposal_id) REFERENCES consolidation_proposals(ns,id),
 FOREIGN KEY(ns,actor) REFERENCES principals(ns,id)
);
