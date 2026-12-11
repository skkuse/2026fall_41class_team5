-- 0003: `ingest` staging schema = 1:1 mirror of the SQLite private_data databases
-- (catalog.db, reviews.db, notices.db). scripts/pg/load_from_sqlite.py replaces these tables verbatim so
-- row counts/hashes can be compared with the SQLite originals; a later transform step (MIGRATION-PLAN.md
-- section 4) maps them into the SDD tables of 0002. Types are the nearest portable equivalents:
-- INTEGER -> BIGINT (0/1 flags stay integers), REAL -> DOUBLE PRECISION, TEXT -> TEXT.
-- No raw data lives in git; these tables are filled only from gitignored private_data/*.db.
CREATE SCHEMA IF NOT EXISTS ingest;

-- catalog.db (tools/ingest/ingest_catalog.py)
CREATE TABLE ingest.courses (
    course_code TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    source      TEXT NOT NULL
);
CREATE TABLE ingest.sections (
    subject_id  TEXT PRIMARY KEY,
    course_code TEXT NOT NULL,
    code        TEXT,
    section     TEXT,
    name        TEXT,
    professor   TEXT,
    credit      DOUBLE PRECISION,
    lecture_id  TEXT,
    source      TEXT NOT NULL,
    type        TEXT,
    target      TEXT
);
CREATE INDEX idx_ingest_sections_course ON ingest.sections(course_code);
CREATE INDEX idx_ingest_sections_lecture ON ingest.sections(lecture_id);
CREATE TABLE ingest.timeplaces (
    subject_id TEXT   NOT NULL,
    seq        TEXT   NOT NULL,
    day        BIGINT,
    day_name   TEXT,
    start      BIGINT,
    "end"      BIGINT,
    start_time TEXT,
    end_time   TEXT,
    place      TEXT,
    source     TEXT   NOT NULL,
    PRIMARY KEY (subject_id, seq)
);
CREATE TABLE ingest.categories (
    category_id   TEXT PRIMARY KEY,
    category_name TEXT,
    source        TEXT NOT NULL
);
CREATE TABLE ingest.category_subjects (
    category_id TEXT NOT NULL,
    subject_id  TEXT NOT NULL,
    source      TEXT NOT NULL,
    PRIMARY KEY (category_id, subject_id)
);

-- reviews.db (tools/ingest/ingest_reviews.py)
CREATE TABLE ingest.pages (
    sha256                TEXT PRIMARY KEY,
    parser_version        TEXT NOT NULL,
    parse_status          TEXT NOT NULL,
    lecture_id            TEXT,
    title_name            TEXT,
    avg_rating            DOUBLE PRECISION,
    avg_rating_stars      DOUBLE PRECISION,
    n_reviews             BIGINT NOT NULL,
    count_multiple_of_20  BIGINT NOT NULL,
    parsed_at             TEXT NOT NULL
);
CREATE TABLE ingest.reviews (
    id            BIGINT PRIMARY KEY,
    page_sha256   TEXT NOT NULL REFERENCES ingest.pages(sha256),
    idx           BIGINT NOT NULL,
    semester_text TEXT,
    year          BIGINT,
    term          TEXT,
    rating        DOUBLE PRECISION,
    upvotes       BIGINT,
    text          TEXT NOT NULL,
    fingerprint   TEXT
);
CREATE INDEX idx_ingest_reviews_page ON ingest.reviews(page_sha256);
CREATE TABLE ingest.files (
    origin          TEXT PRIMARY KEY,
    sha256          TEXT NOT NULL,
    size            BIGINT NOT NULL,
    normalized_path TEXT NOT NULL,
    grammar         TEXT,
    college_no      BIGINT,
    college         TEXT,
    department      TEXT,
    course_name     TEXT,
    codes           TEXT,
    professor       TEXT,
    lecture_key     TEXT,
    map_status      TEXT,
    map_method      TEXT,
    map_confidence  DOUBLE PRECISION,
    map_lecture_id  TEXT,
    map_candidates  TEXT
);

-- notices.db (tools/crawl/store.py)
CREATE TABLE ingest.notices (
    id               BIGINT PRIMARY KEY,
    source_id        TEXT NOT NULL,
    url              TEXT NOT NULL UNIQUE,
    title            TEXT NOT NULL,
    posted_at        TEXT NOT NULL,
    body             TEXT,
    deadline         TEXT,
    deadline_certain BIGINT NOT NULL DEFAULT 0,
    content_hash     TEXT NOT NULL,
    collected_at     TEXT NOT NULL,
    updated_at       TEXT NOT NULL
);
CREATE INDEX idx_ingest_notices_source ON ingest.notices(source_id, posted_at);
CREATE TABLE ingest.fetch_state (
    url           TEXT PRIMARY KEY,
    etag          TEXT,
    last_modified TEXT,
    checked_at    TEXT
);
