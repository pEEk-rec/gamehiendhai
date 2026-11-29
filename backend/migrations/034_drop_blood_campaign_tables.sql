-- The blood donation feature (donor/organization calling campaigns) was removed.
-- Drop its tables on databases that already ran the old 016/019/028/031 migrations.
-- Safe on fresh databases: every statement is IF EXISTS.

DROP TABLE IF EXISTS blood_campaign_messages CASCADE;
DROP TABLE IF EXISTS blood_campaign_donor_attempts CASCADE;
DROP TABLE IF EXISTS blood_campaigns CASCADE;
DROP TABLE IF EXISTS blood_donor_org CASCADE;
DROP TABLE IF EXISTS blood_ngos CASCADE;
DROP TABLE IF EXISTS blood_donors CASCADE;
DROP TABLE IF EXISTS call_worker_pools CASCADE;
