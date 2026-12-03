CREATE SCHEMA IF NOT EXISTS mod_info_channel;

CREATE TABLE IF NOT EXISTS mod_info_channel.announcements (
  id bigserial PRIMARY KEY,
  title text NOT NULL DEFAULT '',
  message text NOT NULL DEFAULT '',
  active boolean NOT NULL DEFAULT true,
  author text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO mod_info_channel.announcements(title, message, active, author)
SELECT
  'Welcome to Info Channel!',
  'Enjoy Live HD/FHD channels, latest movies and series updated daily.',
  true,
  'system'
WHERE NOT EXISTS (SELECT 1 FROM mod_info_channel.announcements);
