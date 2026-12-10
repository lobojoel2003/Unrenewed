-- Unrenewed schema, version 1.
-- Text used for search is normalised in Python (lower case, no accents or
-- punctuation) so the tsvector columns can be plain generated columns.

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE volume (
    id            text PRIMARY KEY,
    title         text NOT NULL,
    year          integer NOT NULL,
    half          smallint CHECK (half IN (1, 2)),
    series        text,
    source        text NOT NULL,
    archive_id    text,
    manifest_url  text,
    is_demo       boolean NOT NULL DEFAULT false,
    page_count    integer NOT NULL DEFAULT 0,
    ocr_engine    text,
    loaded_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE page (
    id             bigserial PRIMARY KEY,
    volume_id      text NOT NULL REFERENCES volume (id) ON DELETE CASCADE,
    seq            integer NOT NULL,
    label          text,
    section        text NOT NULL CHECK (section IN ('registrations', 'renewals', 'other')),
    width          integer NOT NULL,
    height         integer NOT NULL,
    image_service  text,          -- external IIIF Image API base URL
    image_path     text,          -- local image, relative to UNRENEWED_IMAGE_ROOT
    ocr_conf       real,
    UNIQUE (volume_id, seq)
);

CREATE TABLE entry (
    id               bigserial PRIMARY KEY,
    volume_id        text NOT NULL REFERENCES volume (id) ON DELETE CASCADE,
    page_id          bigint NOT NULL REFERENCES page (id) ON DELETE CASCADE,
    ordinal          integer NOT NULL,
    entry_key        text NOT NULL,
    kind             text NOT NULL CHECK (kind IN ('registration', 'renewal')),
    boxes            jsonb NOT NULL DEFAULT '[]',
    ocr_text         text NOT NULL,
    text             text NOT NULL,
    title            text,
    credits          jsonb NOT NULL DEFAULT '[]',
    authors          text,
    claimants        jsonb NOT NULL DEFAULT '[]',
    claimant_text    text,
    reg_number       text,        -- registration: its number; renewal: the number renewed
    reg_class        text,
    reg_date         date,        -- registration: publication/registration; renewal: original
    renewal_number   text,
    renewal_date     date,
    is_arrangement   boolean NOT NULL DEFAULT false,
    issues           text[] NOT NULL DEFAULT '{}',
    ocr_conf         real NOT NULL DEFAULT 0,
    parse_conf       real NOT NULL DEFAULT 0,
    needs_review     boolean NOT NULL DEFAULT false,
    verified         boolean NOT NULL DEFAULT false,
    title_norm       text NOT NULL DEFAULT '',
    authors_norm     text NOT NULL DEFAULT '',
    claimant_norm    text NOT NULL DEFAULT '',
    updated_at       timestamptz NOT NULL DEFAULT now(),
    search tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('simple', title_norm), 'A') ||
        setweight(to_tsvector('simple', authors_norm), 'B') ||
        setweight(to_tsvector('simple', claimant_norm), 'C') ||
        setweight(to_tsvector('simple',
            lower(coalesce(reg_number, '') || ' ' || coalesce(renewal_number, ''))), 'B')
    ) STORED,
    UNIQUE (volume_id, ordinal)
);

CREATE INDEX entry_search_idx ON entry USING gin (search);
CREATE INDEX entry_title_trgm_idx ON entry USING gin (title_norm gin_trgm_ops);
CREATE INDEX entry_reg_number_idx ON entry (reg_number);
CREATE INDEX entry_renewal_number_idx ON entry (renewal_number);
CREATE INDEX entry_kind_date_idx ON entry (kind, reg_date);
CREATE INDEX entry_renewal_date_idx ON entry (renewal_date) WHERE kind = 'renewal';
CREATE INDEX entry_review_idx ON entry (needs_review, verified, parse_conf);
CREATE INDEX entry_key_idx ON entry (volume_id, entry_key);

CREATE TABLE link (
    registration_id  bigint NOT NULL REFERENCES entry (id) ON DELETE CASCADE,
    renewal_id       bigint NOT NULL REFERENCES entry (id) ON DELETE CASCADE,
    method           text NOT NULL,
    score            real NOT NULL,
    PRIMARY KEY (registration_id, renewal_id)
);
CREATE INDEX link_renewal_idx ON link (renewal_id);

-- Proofreading: suggested corrections and their review.
CREATE TABLE correction (
    id             bigserial PRIMARY KEY,
    entry_id       bigint REFERENCES entry (id) ON DELETE SET NULL,
    volume_id      text NOT NULL,
    entry_key      text NOT NULL,
    old_text       text NOT NULL,
    new_text       text NOT NULL,
    note           text,
    submitter      text,
    status         text NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'accepted', 'rejected')),
    created_at     timestamptz NOT NULL DEFAULT now(),
    reviewed_at    timestamptz,
    reviewer_note  text
);
CREATE INDEX correction_status_idx ON correction (status, created_at);
CREATE INDEX correction_entry_idx ON correction (entry_id);
