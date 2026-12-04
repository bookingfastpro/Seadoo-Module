-- Regime en direct : moteur tournant, le boitier releve le regime chaque seconde et
-- envoie un paquet de releves toutes les ~5 s. Le panel les rejoue seconde par seconde.
-- Table tampon : seulement les 10 dernieres minutes (purgee par la fonction ingest).
create table if not exists public.live_batches (
  id        bigint generated always as identity primary key,
  device_id text not null references public.devices (id) on delete cascade,
  ts        timestamptz not null default now(),   -- reception par le serveur
  dt_ms     integer not null default 1000,        -- ecart entre deux releves
  age_ms    integer not null default 0,           -- age du dernier releve a l'envoi
  rpm       jsonb,                                -- [tr/min ...], du plus ancien au plus recent
  speed     jsonb                                 -- [km/h ...] (vitesse lue sur le bus, si decodee)
);
create index if not exists live_batches_ts on public.live_batches (ts);

alter table public.live_batches enable row level security;
create policy "direct : lecture" on public.live_batches for select to authenticated
  using (public.owns_device(device_id));
grant select on public.live_batches to authenticated;
grant select, insert, delete on public.live_batches to service_role;
grant usage, select on all sequences in schema public to service_role;

do $$ begin
  alter publication supabase_realtime add table public.live_batches;
exception when duplicate_object then null; end $$;
