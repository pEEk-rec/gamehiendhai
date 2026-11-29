-- ============================================================
-- Migration 035: saved eye-screening reports
-- ============================================================
-- * eye_screenings.report_path: the report for one screening, written to disk
--   when the result comes in, so it is always ready to open or send.
-- * asha_patients.growth_report_*: the patient's growth report (every visit,
--   both eyes, photos side by side, mm over time), rebuilt after each screening.
-- * eye_referrals.kind/report_path: a referral is either one screening or the
--   patient's growth report; report_path is the exact copy the doctor was sent.
-- Additive, safe to re-run.
-- ============================================================

ALTER TABLE eye_screenings ADD COLUMN IF NOT EXISTS report_path TEXT;

ALTER TABLE asha_patients ADD COLUMN IF NOT EXISTS growth_report_path TEXT;
ALTER TABLE asha_patients ADD COLUMN IF NOT EXISTS growth_report_at TIMESTAMPTZ;

ALTER TABLE eye_referrals ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'screening';
ALTER TABLE eye_referrals ADD COLUMN IF NOT EXISTS report_path TEXT;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'eye_referrals_kind_check') THEN
        ALTER TABLE eye_referrals ADD CONSTRAINT eye_referrals_kind_check CHECK (kind IN ('screening', 'growth'));
    END IF;
END $$;
