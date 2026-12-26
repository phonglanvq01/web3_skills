CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS actors (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL DEFAULT 'agent',
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    actor_id TEXT,
    command TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (actor_id) REFERENCES actors(id)
);

CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    actor_id TEXT,
    run_id TEXT,
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (actor_id) REFERENCES actors(id),
    FOREIGN KEY (run_id) REFERENCES runs(id)
);

CREATE TABLE IF NOT EXISTS attack_surface (
    id TEXT PRIMARY KEY,
    asset TEXT,
    host TEXT,
    port INTEGER,
    scheme TEXT,
    path TEXT,
    method TEXT,
    params_json TEXT NOT NULL DEFAULT '[]',
    auth_context TEXT,
    source_ref TEXT,
    notes TEXT,
    tags_json TEXT NOT NULL DEFAULT '[]',
    confidence TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'candidate',
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    title TEXT,
    content TEXT NOT NULL,
    scope TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    confidence TEXT NOT NULL DEFAULT 'medium',
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    next_step TEXT,
    supersedes_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (supersedes_id) REFERENCES memory(id)
);

CREATE TABLE IF NOT EXISTS findings (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    bug_class TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'medium',
    confidence TEXT NOT NULL DEFAULT 'medium',
    status TEXT NOT NULL DEFAULT 'candidate',
    asset TEXT,
    boundary_crossed TEXT,
    repro_status TEXT NOT NULL DEFAULT 'suspected',
    summary TEXT,
    evidence_summary TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL UNIQUE,
    rel_path TEXT NOT NULL,
    original_name TEXT,
    mime_type TEXT,
    size_bytes INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entity_links (
    src_type TEXT NOT NULL,
    src_id TEXT NOT NULL,
    dst_type TEXT NOT NULL,
    dst_id TEXT NOT NULL,
    relation TEXT NOT NULL DEFAULT 'related_to',
    created_at TEXT NOT NULL,
    PRIMARY KEY (src_type, src_id, dst_type, dst_id, relation)
);

-- intents: the planner's frontier. One row per dispatched direction, so a planner
-- that wakes with a fresh context can tell "already being worked" from "never
-- tried" without re-deriving it from prose. Deliberately its own table rather than
-- rows in `memory`: memory.kind/status are free-form in existing stores (25 kinds,
-- 18 statuses observed), so a CHECK there would reject live data. Here the state
-- machine is fixed, and the CHECKs are what make it trustworthy.
--
-- owner/claimed_at implement the claim lease. A worker that dies mid-run leaves
-- state='running'; reaping returns that row to 'open' after the TTL so the intent
-- is re-dispatchable instead of silently lost.
CREATE TABLE IF NOT EXISTS intents (
    id             TEXT PRIMARY KEY,
    summary        TEXT NOT NULL,
    goal_ref       TEXT,
    asset          TEXT,
    parent_refs_json TEXT NOT NULL DEFAULT '[]',
    scope_json     TEXT NOT NULL DEFAULT '[]',
    done_criteria  TEXT NOT NULL,
    priority       INTEGER NOT NULL DEFAULT 5,
    state          TEXT NOT NULL DEFAULT 'open',
    owner          TEXT,
    claimed_at     TEXT,
    attempts       INTEGER NOT NULL DEFAULT 0,
    result         TEXT,
    blocked_reason TEXT,
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    CONSTRAINT ck_intent_state CHECK (
        state IN ('open', 'running', 'done', 'blocked', 'exhausted', 'dropped')
    ),
    CONSTRAINT ck_intent_summary CHECK (length(trim(summary)) > 0),
    CONSTRAINT ck_intent_criteria CHECK (length(trim(done_criteria)) > 0),
    CONSTRAINT ck_intent_priority CHECK (priority BETWEEN 0 AND 10),
    CONSTRAINT ck_intent_attempts CHECK (attempts >= 0),
    -- A claimed intent must name its owner; a reaped one must not. This is what
    -- stops a half-written claim from looking claimable to a second agent.
    CONSTRAINT ck_intent_claim CHECK (
        (state = 'running' AND owner IS NOT NULL) OR
        (state <> 'running')
    ),
    -- Closed intents must say how they closed.
    CONSTRAINT ck_intent_terminal CHECK (
        state IN ('open', 'running') OR
        state = 'dropped' OR
        length(trim(COALESCE(result, ''))) > 0 OR
        length(trim(COALESCE(blocked_reason, ''))) > 0
    )
);

CREATE INDEX IF NOT EXISTS idx_events_entity ON events(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type, created_at);
CREATE INDEX IF NOT EXISTS idx_surface_host ON attack_surface(host, path, method);
CREATE INDEX IF NOT EXISTS idx_surface_status ON attack_surface(status, confidence);
CREATE INDEX IF NOT EXISTS idx_memory_status ON memory(status, kind, confidence);
CREATE INDEX IF NOT EXISTS idx_findings_status ON findings(status, severity, confidence);
CREATE INDEX IF NOT EXISTS idx_links_src ON entity_links(src_type, src_id);
CREATE INDEX IF NOT EXISTS idx_links_dst ON entity_links(dst_type, dst_id);
-- The frontier query: open intents by priority. Reaping scans the lease instead,
-- hence the second index on (state, claimed_at).
CREATE INDEX IF NOT EXISTS idx_intents_frontier ON intents(state, priority DESC, created_at);
CREATE INDEX IF NOT EXISTS idx_intents_lease ON intents(state, claimed_at);
CREATE INDEX IF NOT EXISTS idx_intents_asset ON intents(asset);
