-- 0002: SDD chapter 7.4 core schema (25 tables), PostgreSQL 16 + pgvector.
-- Source: official SDD 7.4 DDL, copied verbatim apart from page-break noise removal. Do not hand-edit:
-- schema changes go in a NEW numbered migration. Embedding columns are vector(1536) as the SDD specifies;
-- see docs/db/MIGRATION-PLAN.md section 6 for the offline-embedding dimension decision.

CREATE TABLE users (
    user_id          BIGSERIAL    PRIMARY KEY,
    email            VARCHAR(254) NOT NULL UNIQUE CHECK (email LIKE '%@skku.edu'),
    password_hash    VARCHAR(255) NOT NULL,
    login_fail_count SMALLINT     NOT NULL DEFAULT 0,
    locked_until     TIMESTAMPTZ,
    role             VARCHAR(10) NOT NULL DEFAULT 'student'
                     CHECK (role IN ('student', 'admin')),
    onboarding_done BOOLEAN       NOT NULL DEFAULT FALSE,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at    TIMESTAMPTZ
);

CREATE TABLE auth_sessions (
    session_id BIGSERIAL      PRIMARY KEY,
    user_id     BIGINT        NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    token_hash CHAR(64)       NOT NULL UNIQUE,
    device_info VARCHAR(200),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ
);
CREATE INDEX idx_auth_sessions_user ON auth_sessions(user_id) WHERE revoked_at IS NULL;

CREATE TABLE email_verifications (
    verification_id BIGSERIAL    PRIMARY KEY,
    email           VARCHAR(254) NOT NULL,
    purpose         VARCHAR(10) NOT NULL CHECK (purpose IN ('signup', 'reset')),
    code_hash       CHAR(64)     NOT NULL,
    attempt_count   SMALLINT     NOT NULL DEFAULT 0 CHECK (attempt_count <= 5),
    expires_at      TIMESTAMPTZ NOT NULL,
    verified_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_email_verifications_email
    ON email_verifications(email, purpose, created_at DESC);

CREATE TABLE user_profiles (
    user_id          BIGINT       PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    name             VARCHAR(50) NOT NULL,
    student_id       CHAR(10)     NOT NULL UNIQUE CHECK (student_id ~ '^20[0-9]{8}$'),
    department       VARCHAR(100) NOT NULL,
    admission_year   SMALLINT     NOT NULL,
    residence        VARCHAR(10) CHECK (residence IN ('commute', 'dorm')),
    commute_minutes SMALLINT      CHECK (commute_minutes BETWEEN 0 AND 180),
    club_divisions   JSONB        NOT NULL DEFAULT '[]'::jsonb,
    preference       JSONB        NOT NULL DEFAULT '{}'::jsonb,
    checklist_status JSONB        NOT NULL DEFAULT '{}'::jsonb,
    notify_offsets   SMALLINT[]   NOT NULL DEFAULT '{3,1}',
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (admission_year = CAST(substr(student_id, 1, 4) AS SMALLINT))
);
-- 입학년도 상한(현재 연도 이하)은 날짜에 따라 바뀌므로 ProfileService 에서 검사한다.

CREATE TABLE onboarding_drafts (
    user_id      BIGINT      PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,

     current_step SMALLINT    NOT NULL CHECK (current_step BETWEEN 1 AND 2),
     answers      JSONB       NOT NULL,
     updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE completed_courses (
    record_id   BIGSERIAL    PRIMARY KEY,
    user_id     BIGINT       NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    course_code VARCHAR(20) NOT NULL,
    course_name VARCHAR(200) NOT NULL,
    credits     NUMERIC(3,1) NOT NULL,
    category    VARCHAR(30) NOT NULL,
    area        VARCHAR(50),
    semester    VARCHAR(10) CHECK (semester ~ '^[0-9]{4}-(1|2|S|W)$'),
    source      VARCHAR(10) NOT NULL CHECK (source IN ('text', 'pdf', 'search')),
    UNIQUE (user_id, course_code, semester)
);

-- 7.4.2. School Information and Academic Data
CREATE TABLE crawl_targets (
    target_id      BIGSERIAL     PRIMARY KEY,
    url            VARCHAR(2048) NOT NULL UNIQUE,
    name           VARCHAR(100) NOT NULL,
    type           VARCHAR(20)   NOT NULL CHECK (type IN ('notice_board',
                   'guide_page', 'syllabus', 'activity')),
    crawl_interval VARCHAR(10)   NOT NULL CHECK (crawl_interval IN ('6h', 'daily',
                   'semester')),
    active         BOOLEAN       NOT NULL DEFAULT TRUE,
    last_run_at    TIMESTAMPTZ,
    last_status    VARCHAR(10)   CHECK (last_status IN ('success', 'failure')),
    last_error     TEXT,
    added_by       BIGINT        NOT NULL REFERENCES users(user_id)
);

CREATE TABLE crawl_run_logs (
    run_id        BIGSERIAL    PRIMARY KEY,
    target_id     BIGINT       NOT NULL REFERENCES crawl_targets(target_id) ON DELETE CASCADE,
    trigger       VARCHAR(10) NOT NULL CHECK (trigger IN ('schedule', 'manual')),
    started_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    status        VARCHAR(10) NOT NULL CHECK (status IN ('running', 'success',
                  'failure')),
    changed_count INT          NOT NULL DEFAULT 0,
    error         TEXT
);
CREATE INDEX idx_crawl_run_logs_target ON crawl_run_logs(target_id, started_at DESC);

CREATE TABLE notices (
    notice_id        BIGSERIAL     PRIMARY KEY,
    title            VARCHAR(500) NOT NULL,
    body             TEXT          NOT NULL,
    summary          TEXT,
    source_url       VARCHAR(2048) NOT NULL UNIQUE,
    source_site      BIGINT        NOT NULL REFERENCES crawl_targets(target_id),
    posted_at        DATE          NOT NULL,
    deadline         DATE,
    deadline_certain BOOLEAN       NOT NULL DEFAULT FALSE,
    target_tags      JSONB         NOT NULL DEFAULT '[]'::jsonb,
    content_hash     CHAR(64)      NOT NULL,
    collected_at     TIMESTAMPTZ   NOT NULL DEFAULT now()
);
CREATE INDEX idx_notices_deadline ON notices(deadline) WHERE deadline IS NOT NULL;

CREATE INDEX idx_notices_tags ON notices USING GIN (target_tags);

CREATE TABLE guide_cards (
    card_id            BIGSERIAL    PRIMARY KEY,
    category           VARCHAR(30) NOT NULL,
    title              VARCHAR(200) NOT NULL,
    body               TEXT         NOT NULL,
    source_urls        JSONB        NOT NULL CHECK (jsonb_array_length(source_urls) >= 1),
    updated_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    checked_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    status             VARCHAR(12) NOT NULL DEFAULT 'ok'
                       CHECK (status IN ('ok', 'needs_check')),
    is_checklist       BOOLEAN      NOT NULL DEFAULT FALSE,
    checklist_deadline DATE
);

CREATE TABLE courses (
    course_id    VARCHAR(40)    PRIMARY KEY, -- 학기 + 과목 코드 + 분반 (예: 2026-1_SWE3002_41)
    course_code VARCHAR(20)     NOT NULL,
    section      VARCHAR(10)    NOT NULL,
    semester     VARCHAR(10)    NOT NULL,
    course_name VARCHAR(200) NOT NULL,
    department   VARCHAR(100) NOT NULL,
    credits      NUMERIC(3,1) NOT NULL,
    category     VARCHAR(30)    NOT NULL,
    professor    VARCHAR(100),
    schedule     JSONB          NOT NULL, -- [{"day":"MON","start":"09:00","end":"10:15"}]
    classroom    VARCHAR(100),
    syllabus_url VARCHAR(2048),
    indexed_at   TIMESTAMPTZ,
    UNIQUE (semester, course_code, section)
);
CREATE INDEX idx_courses_code ON courses(course_code);

CREATE TABLE graduation_rules (
    rule_id             BIGSERIAL     PRIMARY KEY,
    department          VARCHAR(100) NOT NULL,
    admission_year      SMALLINT      NOT NULL,
    total_credits       SMALLINT      NOT NULL,
    category_credits    JSONB         NOT NULL, -- 키: 이수구분·영역 (예: {"전공코어": 21, "교양": 30})
    required_courses    JSONB         NOT NULL DEFAULT '[]'::jsonb,
    recommended_courses JSONB         NOT NULL DEFAULT '{}'::jsonb,
    source_url          VARCHAR(2048) NOT NULL,
    updated_by          BIGINT        NOT NULL REFERENCES users(user_id),
    updated_at          TIMESTAMPTZ   NOT NULL DEFAULT now(),
    UNIQUE (department, admission_year)
);

CREATE TABLE activities (
    activity_id   BIGSERIAL      PRIMARY KEY,
    name          VARCHAR(200) NOT NULL,
    category      VARCHAR(20)    NOT NULL CHECK (category IN ('club',
                  'extracurricular', 'student_council', 'external')),
    division      VARCHAR(20)    CHECK (division IN ('performing_arts',
                  'instrumental', 'culture_creation', 'hobby', 'sports',
                  'religion', 'academic_social', 'volunteer', 'science_tech')),
    campus        VARCHAR(10)    CHECK (campus IN ('humanities', 'natural', 'both')),
    description   TEXT           NOT NULL,
    meeting_info VARCHAR(200),
    tags          JSONB          NOT NULL DEFAULT '[]'::jsonb,
    recruit_start DATE,
    recruit_end   DATE,
    apply_url     VARCHAR(2048),

    source        VARCHAR(10)   NOT NULL CHECK (source IN ('crawl', 'admin', 'booklet')),
    registered_by BIGINT        REFERENCES users(user_id),
    updated_at    TIMESTAMPTZ   NOT NULL DEFAULT now(),
    CHECK ((category = 'club') = (division IS NOT NULL)),
    CHECK (category = 'club' OR recruit_end IS NOT NULL),
    CHECK (recruit_start IS NULL OR recruit_end IS NULL OR recruit_start <= recruit_end)
);
CREATE INDEX idx_activities_recruit_end ON activities(recruit_end);
CREATE INDEX idx_activities_division ON activities(division) WHERE category = 'club';

-- 7.4.3. Personalization and Agent Data
CREATE TABLE timetables (
    timetable_id BIGSERIAL     PRIMARY KEY,
    user_id       BIGINT       NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    semester      VARCHAR(10) NOT NULL,
    total_credits NUMERIC(4,1) NOT NULL,
    conditions    JSONB        NOT NULL,
    reason        TEXT,
    is_saved      BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_timetables_user ON timetables(user_id, is_saved);

CREATE TABLE timetable_courses (
    timetable_id BIGINT      NOT NULL REFERENCES timetables(timetable_id) ON DELETE CASCADE,
    course_id    VARCHAR(40) NOT NULL REFERENCES courses(course_id),
    reason       TEXT,
    PRIMARY KEY (timetable_id, course_id)
);

CREATE TABLE briefings (
    briefing_id BIGSERIAL    PRIMARY KEY,
    user_id     BIGINT       NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    notice_id   BIGINT       NOT NULL REFERENCES notices(notice_id) ON DELETE CASCADE,
    brief_date DATE          NOT NULL,
    rank        SMALLINT     NOT NULL CHECK (rank BETWEEN 1 AND 10),
    score       REAL         NOT NULL,
    reason      VARCHAR(100) NOT NULL,
    is_pinned   BOOLEAN      NOT NULL DEFAULT FALSE,
    viewed_at   TIMESTAMPTZ,
    UNIQUE (user_id, brief_date, notice_id),
    UNIQUE (user_id, brief_date, rank)
);

CREATE TABLE episodic_events (
    event_id    BIGSERIAL   PRIMARY KEY,
    user_id     BIGINT      NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    event_type VARCHAR(20) NOT NULL CHECK (event_type IN ('view', 'search',
                'recommend', 'participate', 'not_interested', 'save', 'pin')),
    target_type VARCHAR(20) NOT NULL CHECK (target_type IN ('notice', 'guide_card',
                'activity', 'timetable', 'chat')),
    target_id   VARCHAR(40) NOT NULL,
    context     JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_episodic_user_time ON episodic_events(user_id, created_at DESC);

-- EpisodicEvent 는 추가만 허용한다 (SRS Table 3.67)
CREATE FUNCTION forbid_update() RETURNS trigger AS $$
BEGIN
     RAISE EXCEPTION 'episodic_events is append-only';
END;

$$ LANGUAGE plpgsql;
CREATE TRIGGER trg_episodic_no_update BEFORE UPDATE ON episodic_events
    FOR EACH ROW EXECUTE FUNCTION forbid_update();

CREATE TABLE chat_logs (
    chat_id       BIGSERIAL    PRIMARY KEY,
    user_id       BIGINT       NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    session_id    UUID         NOT NULL,
    question      VARCHAR(500) NOT NULL CHECK (char_length(question) BETWEEN 1 AND 500),
    answer        TEXT,
    sources       JSONB        NOT NULL DEFAULT '[]'::jsonb,
    status        VARCHAR(15) NOT NULL CHECK (status IN ('answered', 'held',
                  'out_of_scope', 'error')),
    verify_result JSONB        NOT NULL,
    agent_trace   JSONB        NOT NULL,
    rating        VARCHAR(4)   CHECK (rating IN ('up', 'down')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (status <> 'answered' OR jsonb_array_length(sources) >= 1)
);
CREATE INDEX idx_chat_logs_session ON chat_logs(user_id, session_id, created_at);

CREATE TABLE review_cases (
    case_id       BIGSERIAL   PRIMARY KEY,
    chat_id       BIGINT      NOT NULL UNIQUE REFERENCES chat_logs(chat_id) ON DELETE CASCADE,
    reason        VARCHAR(15) NOT NULL CHECK (reason IN ('down_rating', 'held')),
    status        VARCHAR(10) NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending', 'done')),
    result        VARCHAR(20) CHECK (result IN ('add_knowledge', 'fix_prompt',
                  'no_issue')),
    added_sources JSONB,
    note          TEXT,
    reviewed_by   BIGINT      REFERENCES users(user_id),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at   TIMESTAMPTZ
);

CREATE TABLE knowledge_chunks (
    chunk_id    BIGSERIAL     PRIMARY KEY,
    source_type VARCHAR(20)   NOT NULL CHECK (source_type IN ('notice',
                'guide_card', 'syllabus', 'admin_doc')),
    source_id   VARCHAR(60)   NOT NULL,
    source_url VARCHAR(2048) NOT NULL,
    chunk_index INT           NOT NULL,
    content     TEXT          NOT NULL,
    embedding   vector(1536) NOT NULL,
    metadata    JSONB         NOT NULL DEFAULT '{}'::jsonb, -- 학과, 학점, 이수구분, 수업 시간, 주차
    posted_at   DATE,
    indexed_at TIMESTAMPTZ    NOT NULL DEFAULT now(),
    UNIQUE (source_type, source_id, chunk_index)
);
CREATE INDEX idx_knowledge_embedding ON knowledge_chunks
    USING hnsw (embedding vector_cosine_ops);
CREATE INDEX idx_knowledge_metadata ON knowledge_chunks USING GIN (metadata);

-- 7.4.4. Notification and Operations Data
CREATE TABLE push_subscriptions (
    subscription_id BIGSERIAL     PRIMARY KEY,
    user_id         BIGINT        NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    endpoint        VARCHAR(2048) NOT NULL UNIQUE,
    keys            JSONB         NOT NULL,
    device_info     VARCHAR(200),
    created_at      TIMESTAMPTZ   NOT NULL DEFAULT now()

);

CREATE TABLE notification_logs (
    notification_id BIGSERIAL    PRIMARY KEY,
    user_id         BIGINT       NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    target_type     VARCHAR(10) NOT NULL CHECK (target_type IN ('notice', 'activity')),
    target_id       BIGINT       NOT NULL,
    notify_offset   SMALLINT     NOT NULL,
    title           VARCHAR(200) NOT NULL,
    scheduled_at    TIMESTAMPTZ NOT NULL,
    sent_at         TIMESTAMPTZ,
    read_at         TIMESTAMPTZ,
    UNIQUE (user_id, target_type, target_id, notify_offset)
);
CREATE INDEX idx_notification_due ON notification_logs(scheduled_at) WHERE sent_at IS NULL;

CREATE TABLE audit_logs (
    log_id      BIGSERIAL    PRIMARY KEY,
    actor_id    BIGINT       REFERENCES users(user_id) ON DELETE SET NULL,
    action      VARCHAR(50) NOT NULL,
    target_type VARCHAR(30) NOT NULL,
    target_id   VARCHAR(60),
    result      VARCHAR(10) NOT NULL CHECK (result IN ('success', 'failure')),
    detail      JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 7.4.5. Course Review Data (권장)
CREATE TABLE lecture_reviews (
    course_name VARCHAR(200) NOT NULL,
    professor    VARCHAR(100) NOT NULL,
    avg_rating   NUMERIC(2,1) CHECK (avg_rating BETWEEN 0 AND 5),
    review_count INT           NOT NULL DEFAULT 0,
    attributes   JSONB         NOT NULL DEFAULT '{}'::jsonb,
    reviews      JSONB         NOT NULL DEFAULT '[]'::jsonb,
    source_hash CHAR(64)       NOT NULL UNIQUE,
    parsed_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (course_name, professor)
);

CREATE TABLE review_summaries (
    course_name VARCHAR(200) NOT NULL,
    professor     VARCHAR(100) NOT NULL,
    summary       TEXT          NOT NULL,
    pros          JSONB         NOT NULL DEFAULT '[]'::jsonb,
    cons          JSONB         NOT NULL DEFAULT '[]'::jsonb,
    workload      VARCHAR(200),
    embedding     vector(1536),
    review_count INT            NOT NULL,
    model         VARCHAR(50) NOT NULL,
    generated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (course_name, professor),
    FOREIGN KEY (course_name, professor)
         REFERENCES lecture_reviews(course_name, professor) ON DELETE CASCADE
);
CREATE INDEX idx_review_summaries_embedding ON review_summaries
    USING hnsw (embedding vector_cosine_ops);
