-- ============================================================
-- Migration 032: ASHA worker portal + pterygium eye screening
-- ============================================================
-- Additive only, safe to re-run.
--   * ASHA worker accounts + server-side sessions (own auth, like the NGO portal)
--   * doctors gain location + contact columns (for "nearest eye doctor")
--   * eye_screenings: one row per eye photographed by an ASHA worker
--   * eye_referrals: report sent to an ophthalmologist
--   * demo ophthalmologists (fictional) in Hyderabad, coastal Andhra and Karnataka
--   * demo ASHA account: asha@caresync.local / asha12345
-- ============================================================

-- 1. ASHA workers
CREATE TABLE IF NOT EXISTS asha_workers (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name           TEXT NOT NULL,
    email          TEXT NOT NULL,
    phone          TEXT,
    password_hash  TEXT NOT NULL,
    village        TEXT,
    district       TEXT,
    state          TEXT,
    latitude       DOUBLE PRECISION,
    longitude      DOUBLE PRECISION,
    is_active      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_asha_workers_email ON asha_workers (lower(email));

CREATE TABLE IF NOT EXISTS asha_sessions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    token_hash  TEXT NOT NULL UNIQUE,
    worker_id   UUID NOT NULL REFERENCES asha_workers(id) ON DELETE CASCADE,
    expires_at  TIMESTAMPTZ NOT NULL,
    revoked_at  TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_asha_sessions_worker ON asha_sessions (worker_id);

-- 2. Doctor location + contact
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS city          TEXT;
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS clinic_name   TEXT;
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS address       TEXT;
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS latitude      DOUBLE PRECISION;
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS longitude     DOUBLE PRECISION;
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS contact_email TEXT;
ALTER TABLE doctors ADD COLUMN IF NOT EXISTS contact_phone TEXT;

-- 3. Screenings
CREATE TABLE IF NOT EXISTS eye_screenings (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    worker_id           UUID NOT NULL REFERENCES asha_workers(id) ON DELETE CASCADE,
    person_name         TEXT NOT NULL,
    person_phone        TEXT,
    person_key          TEXT,              -- normalised phone or name+village, links repeat visits
    age                 INTEGER,
    sex                 TEXT,
    village             TEXT,
    latitude            DOUBLE PRECISION,
    longitude           DOUBLE PRECISION,
    occupation          TEXT,
    eye                 TEXT NOT NULL DEFAULT 'unknown' CHECK (eye IN ('left', 'right', 'unknown')),
    answers             JSONB NOT NULL DEFAULT '{}'::JSONB,
    image_path          TEXT,
    overlay_path        TEXT,
    heatmap_path        TEXT,
    quality             JSONB NOT NULL DEFAULT '{}'::JSONB,
    image_result        JSONB NOT NULL DEFAULT '{}'::JSONB,
    risk_result         JSONB NOT NULL DEFAULT '{}'::JSONB,
    progression         JSONB NOT NULL DEFAULT '{}'::JSONB,
    explanation         JSONB NOT NULL DEFAULT '[]'::JSONB,
    pterygium_probability DOUBLE PRECISION,
    grade               INTEGER,
    encroachment_mm     DOUBLE PRECISION,
    severity            TEXT NOT NULL CHECK (severity IN ('retake', 'none', 'low', 'moderate', 'high')),
    recommendation      TEXT,
    status              TEXT NOT NULL DEFAULT 'completed',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_eye_screenings_worker ON eye_screenings (worker_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_eye_screenings_person ON eye_screenings (person_key, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_eye_screenings_severity ON eye_screenings (severity);

-- 4. Referrals
CREATE TABLE IF NOT EXISTS eye_referrals (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    screening_id  UUID NOT NULL REFERENCES eye_screenings(id) ON DELETE CASCADE,
    doctor_id     UUID NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
    distance_km   DOUBLE PRECISION,
    urgency       TEXT NOT NULL DEFAULT 'routine' CHECK (urgency IN ('urgent', 'routine')),
    trigger       TEXT NOT NULL DEFAULT 'auto' CHECK (trigger IN ('auto', 'manual')),
    status        TEXT NOT NULL DEFAULT 'sent' CHECK (status IN ('sent', 'acknowledged', 'appointment_booked', 'seen', 'closed')),
    delivery      JSONB NOT NULL DEFAULT '{}'::JSONB,
    doctor_note   TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_eye_referral_screening_doctor UNIQUE (screening_id, doctor_id)
);
CREATE INDEX IF NOT EXISTS idx_eye_referrals_doctor ON eye_referrals (doctor_id, created_at DESC);

-- 5. Demo ophthalmologists (fictional people at real locality coordinates).
--    Three have logins (password: eyecare123) so the referral inbox can be demoed.
INSERT INTO user_accounts (id, role, email, username, mobile, password)
VALUES
    ('7b1e0000-0000-4000-8000-000000000001', 'doctor', 'eye.hyderabad@caresync.local', 'Dr. Farhana Siddiqui', '9000000001', 'eyecare123'),
    ('7b1e0000-0000-4000-8000-000000000002', 'doctor', 'eye.machilipatnam@caresync.local', 'Dr. Srinivas Rao', '9000000002', 'eyecare123'),
    ('7b1e0000-0000-4000-8000-000000000003', 'doctor', 'eye.hubli@caresync.local', 'Dr. Rohan Patil', '9000000003', 'eyecare123')
ON CONFLICT DO NOTHING;

WITH seed(auth_user_id, name, city, clinic, address, lat, lon, phone) AS (
    VALUES
    ('7b1e0000-0000-4000-8000-000000000001', 'Dr. Farhana Siddiqui (Banjara Hills, Hyderabad)', 'Hyderabad', 'Sight First Eye Clinic', 'Road No. 12, Banjara Hills, Hyderabad', 17.4126, 78.4482, '9000000001'),
    ('seed-eye-secunderabad', 'Dr. Venkat Reddy (Secunderabad, Hyderabad)', 'Hyderabad', 'Clear Vision Eye Centre', 'SD Road, Secunderabad', 17.4399, 78.4983, '9000000004'),
    ('seed-eye-lbnagar', 'Dr. Lakshmi Prasanna (LB Nagar, Hyderabad)', 'Hyderabad', 'Netra Eye Hospital', 'LB Nagar Main Road, Hyderabad', 17.3457, 78.5522, '9000000005'),
    ('seed-eye-kukatpally', 'Dr. Imran Qureshi (Kukatpally, Hyderabad)', 'Hyderabad', 'Drishti Eye Care', 'KPHB Colony, Kukatpally, Hyderabad', 17.4948, 78.3996, '9000000006'),
    ('7b1e0000-0000-4000-8000-000000000002', 'Dr. Srinivas Rao (Machilipatnam, Andhra Pradesh)', 'Machilipatnam', 'Coastal Eye Hospital', 'Main Road, Machilipatnam', 16.1875, 81.1389, '9000000002'),
    ('seed-eye-kakinada', 'Dr. Padmavathi Naidu (Kakinada, Andhra Pradesh)', 'Kakinada', 'Sagar Eye Clinic', 'Main Road, Kakinada', 16.9891, 82.2475, '9000000007'),
    ('7b1e0000-0000-4000-8000-000000000003', 'Dr. Rohan Patil (Hubli, Karnataka)', 'Hubli', 'Hubli Eye Care Centre', 'Deshpande Nagar, Hubli', 15.3647, 75.1240, '9000000003'),
    ('seed-eye-udupi', 'Dr. Deepa Hegde (Udupi, Karnataka)', 'Udupi', 'Kadal Eye Clinic', 'Court Road, Udupi', 13.3409, 74.7421, '9000000008')
)
INSERT INTO doctors (auth_user_id, name, specialty, language, consultation_type, fee, rating_avg, rating_count,
                     active, is_available, city, clinic_name, address, latitude, longitude, contact_phone)
SELECT s.auth_user_id, s.name, 'Ophthalmology', 'English, Hindi, Telugu', 'hybrid', 400, 4.6, 40,
       TRUE, TRUE, s.city, s.clinic, s.address, s.lat, s.lon, s.phone
FROM seed s
WHERE NOT EXISTS (SELECT 1 FROM doctors d WHERE d.auth_user_id = s.auth_user_id);

-- 6. Demo ASHA worker (password: asha12345)
INSERT INTO asha_workers (name, email, phone, password_hash, village, district, state, latitude, longitude)
SELECT 'Sunitha (ASHA, demo)', 'asha@caresync.local', '9000000100',
       'pbkdf2_sha256$200000$fYqMf+sATnYqlUhSX42WkQ==$+jwMNaglfHfl/cvcfhFRC6zc9p8DtAeoi3v8R4jJtQU=',
       'Shamshabad', 'Rangareddy', 'Telangana', 17.2403, 78.4294
WHERE NOT EXISTS (SELECT 1 FROM asha_workers WHERE lower(email) = 'asha@caresync.local');
