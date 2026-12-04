-- Contact leger en veille connectee (mode Reactif) : toutes les ping_interval_s, le
-- boitier demande s'il a des ordres (mise a jour, blocage...) sans allumer son GPS.
-- last_ping = dernier contact leger (last_seen reste celui des points complets).
alter table public.devices add column if not exists ping_interval_s integer not null default 120
  check (ping_interval_s between 30 and 3600);
alter table public.devices add column if not exists last_ping timestamptz;
grant select (ping_interval_s, last_ping) on public.devices to authenticated;
grant update (ping_interval_s) on public.devices to authenticated;
