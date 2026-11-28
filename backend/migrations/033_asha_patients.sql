-- ============================================================
-- Migration 033: ASHA patient registry
-- ============================================================
-- Every ASHA worker keeps a list of the people they have registered.
-- Screenings link to a patient, so a patient's history (both eyes,
-- growth over time, referrals) is in one place. Additive, safe to re-run.
-- ============================================================

CREATE TABLE IF NOT EXISTS asha_patients (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    worker_id   UUID NOT NULL REFERENCES asha_workers(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    phone       TEXT,
    age         INTEGER,
    sex         TEXT,
    village     TEXT,
    occupation  TEXT,
    latitude    DOUBLE PRECISION,
    longitude   DOUBLE PRECISION,
    notes       TEXT,
    person_key  TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_asha_patients_worker ON asha_patients (worker_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_asha_patients_key ON asha_patients (worker_id, person_key);

ALTER TABLE eye_screenings ADD COLUMN IF NOT EXISTS patient_id UUID REFERENCES asha_patients(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_eye_screenings_patient ON eye_screenings (patient_id, eye, created_at DESC);

-- Backfill: one patient per (worker, person_key) from existing screenings.
INSERT INTO asha_patients (worker_id, name, phone, age, sex, village, occupation, latitude, longitude, person_key, created_at)
SELECT DISTINCT ON (s.worker_id, s.person_key)
       s.worker_id, s.person_name, s.person_phone, s.age, s.sex, s.village, s.occupation,
       s.latitude, s.longitude, s.person_key, s.created_at
FROM eye_screenings s
WHERE s.patient_id IS NULL
  AND s.person_key IS NOT NULL
  AND NOT EXISTS (
      SELECT 1 FROM asha_patients p WHERE p.worker_id = s.worker_id AND p.person_key = s.person_key
  )
ORDER BY s.worker_id, s.person_key, s.created_at DESC;

UPDATE eye_screenings s
SET patient_id = p.id
FROM asha_patients p
WHERE s.patient_id IS NULL AND p.worker_id = s.worker_id AND p.person_key = s.person_key;
