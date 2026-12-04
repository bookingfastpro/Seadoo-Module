-- Voyants et defauts moteur. Le boitier apprend l'etat normal du bus (5 min moteur
-- tournant) puis signale chaque ecart : identifiant, octet, valeur, bits ecartes.
-- Le super-admin nomme les ecarts (« Surchauffe »...) ; un ecart nomme allume un voyant
-- dans le panel et previent le client.

-- Apprentissage : epoque (changee par le panel pour tout reapprendre) et avancement.
alter table public.devices add column if not exists watch_epoch integer not null default 1;
alter table public.devices add column if not exists watch_pct integer;
alter table public.devices add column if not exists flags_active jsonb not null default '[]'::jsonb;  -- noms des voyants allumes
grant select (watch_epoch, watch_pct, flags_active) on public.devices to authenticated;
grant update (watch_epoch, watch_pct) on public.devices to authenticated;

-- Voyants connus : un ecart (identifiant, octet, bits) = un nom. Par modele de vehicule.
create table if not exists public.can_flags (
  id               bigint generated always as identity primary key,
  vehicle_model_id text,                       -- null = tous les modeles
  can_id           integer not null,
  byte             smallint not null,          -- 255 = identifiant inconnu en marche normale
  mask             smallint not null default 0, -- bits concernes (0 = n'importe lequel)
  name             text not null check (length(trim(name)) between 1 and 40),
  notify           boolean not null default true,   -- alerte au client
  created_at       timestamptz not null default now()
);
alter table public.can_flags enable row level security;
drop policy if exists "voyants : lecture" on public.can_flags;
drop policy if exists "voyants : admin" on public.can_flags;
create policy "voyants : lecture" on public.can_flags for select to authenticated using (true);
create policy "voyants : admin" on public.can_flags for all to authenticated
  using (public.is_admin()) with check (public.is_admin());
grant select, insert, update, delete on public.can_flags to authenticated;
grant all on public.can_flags to service_role;

-- Ecarts recus des boitiers (pour les identifier) : super-admin seulement.
create table if not exists public.can_events (
  id        bigint generated always as identity primary key,
  device_id text not null references public.devices (id) on delete cascade,
  ts        timestamptz not null,
  can_id    integer not null,
  byte      smallint not null,
  val       smallint not null,
  dev       smallint not null,                 -- bits sortis de l'etat normal
  is_on     boolean not null,                  -- true = apparition, false = retour a la normale
  flag_id   bigint references public.can_flags (id) on delete set null
);
create index if not exists can_events_device_ts on public.can_events (device_id, ts desc);
alter table public.can_events enable row level security;
drop policy if exists "ecarts : admin" on public.can_events;
create policy "ecarts : admin" on public.can_events for select to authenticated using (public.is_admin());
grant select on public.can_events to authenticated;
grant all on public.can_events to service_role;
