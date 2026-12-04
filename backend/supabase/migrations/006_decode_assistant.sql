-- Assistant de decodage du bus CAN, pilote depuis le tableau de bord.
--
-- Chaque etape (moteur coupe, ralenti, 3000 tr/min, 30 km/h...) est une ligne de
-- decode_steps. Le tableau de bord la passe a 'recording' puis 'stopping' ; le
-- boitier (en mode sniffer) le voit dans la reponse de la fonction ingest,
-- resume les trames de l'etape et renvoie ce resume, qui passe l'etape a 'done'.
create table if not exists public.decode_steps (
  id          uuid primary key default gen_random_uuid(),
  device_id   text not null references public.devices (id) on delete cascade,
  step_key    text not null,                    -- base, ralenti, rpm3000, v30...
  label       text not null,
  ref_kind    text check (ref_kind in ('rpm', 'speed_kmh', 'fuel_pct', 'engine_hours', 'coolant_c')),
  ref_value   double precision,                 -- valeur lue au compteur pendant l'etape
  state       text not null default 'pending'
              check (state in ('pending', 'recording', 'stopping', 'done')),
  started_at  timestamptz,
  ended_at    timestamptz,
  frames      bigint,                           -- progression pendant l'etape, total a la fin
  summary     jsonb,                            -- resume envoye par le boitier
  created_at  timestamptz not null default now()
);
create index if not exists decode_steps_device on public.decode_steps (device_id, created_at);

alter table public.decode_steps enable row level security;
create policy "assistant decodage" on public.decode_steps
  for all to authenticated using (true) with check (true);
grant select, insert, update, delete on public.decode_steps to authenticated;
grant select, insert, update, delete on public.decode_steps to service_role;

-- decode_active : assistant ouvert => le boitier contacte le serveur toutes les 5 s.
-- signals / signals_ver : decodage choisi dans le tableau de bord, envoye au
-- boitier sans reflasher ; signals_applied_ver : version que le boitier a confirmee.
alter table public.devices add column if not exists decode_active boolean not null default false;
alter table public.devices add column if not exists signals jsonb;
alter table public.devices add column if not exists signals_ver integer not null default 0;
alter table public.devices add column if not exists signals_applied_ver integer;

grant select (decode_active, signals, signals_ver, signals_applied_ver) on public.devices to authenticated;
grant update (decode_active, signals, signals_ver) on public.devices to authenticated;
