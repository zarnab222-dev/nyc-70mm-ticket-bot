CREATE TABLE IF NOT EXISTS ticket_alarm (
  slot boolean PRIMARY KEY DEFAULT true CHECK (slot),
  email text,
  confirm_hash text UNIQUE,
  confirmation_count integer NOT NULL DEFAULT 0,
  expires_at timestamptz,
  requested_at timestamptz,
  confirmed_at timestamptz,
  cancelled boolean NOT NULL DEFAULT false,
  mail_attempt_at timestamptz,
  mail_attempt_url text,
  mail_receipt text,
  checked_at timestamptz,
  healthy boolean NOT NULL DEFAULT false,
  starts_at timestamptz,
  buy_url text
);
INSERT INTO ticket_alarm (slot) VALUES (true) ON CONFLICT DO NOTHING;
