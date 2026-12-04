-- Balades : chaque module a un point de depart (cercle sur la carte, pose depuis le
-- panel). Une balade commence quand le jet-ski sort du cercle et se termine quand il y
-- revient. A la fin, son trace et ses chiffres sont enregistres dans public.rides.
-- Tout se fait ici, a chaque point GPS recu (pas besoin de toucher au boitier).

-- ---------- Point de depart ----------
alter table public.devices add column if not exists home_lat double precision;
alter table public.devices add column if not exists home_lon double precision;
alter table public.devices add column if not exists home_radius_m integer
  check (home_radius_m is null or home_radius_m between 20 and 5000);
grant select (home_lat, home_lon, home_radius_m) on public.devices to authenticated;
grant update (home_lat, home_lon, home_radius_m) on public.devices to authenticated;

-- ---------- Balades ----------
create table if not exists public.rides (
  id            bigint generated always as identity primary key,
  device_id     text not null references public.devices (id) on delete cascade,
  started_at    timestamptz not null,
  ended_at      timestamptz,                  -- null = balade en cours
  distance_m    real,
  max_kmh       real,
  avg_kmh       real,                         -- distance / duree
  max_rpm       real,
  fuel_start    real,
  fuel_end      real,
  hours_start   real,
  hours_end     real,
  track         jsonb                         -- [[lat, lon, km/h], ...] dans l'ordre
);
create index if not exists rides_device on public.rides (device_id, started_at desc);
create unique index if not exists rides_one_open on public.rides (device_id) where ended_at is null;
alter table public.rides enable row level security;
drop policy if exists "balades : lecture" on public.rides;
drop policy if exists "balades : suppression" on public.rides;
create policy "balades : lecture" on public.rides for select to authenticated
  using (public.sees_device(device_id));
create policy "balades : suppression" on public.rides for delete to authenticated
  using (public.owns_device(device_id));
grant select, delete on public.rides to authenticated;
grant all on public.rides to service_role;

-- Distance entre deux points (metres).
create or replace function public.dist_m(lat1 double precision, lon1 double precision,
                                         lat2 double precision, lon2 double precision)
  returns double precision language sql immutable as $$
  select 2 * 6371000 * asin(sqrt(
    power(sin(radians(lat2 - lat1) / 2), 2) +
    cos(radians(lat1)) * cos(radians(lat2)) * power(sin(radians(lon2 - lon1) / 2), 2)));
$$;

-- Termine une balade : calcule ses chiffres et garde son trace. Trop courte (moins
-- d'une minute ou de 150 m : le GPS a tremble au bord du cercle) = supprimee.
create or replace function public.ride_close(p_ride bigint, p_end timestamptz) returns void
  language plpgsql security definer set search_path = public as $$
declare
  r public.rides;
  dist double precision; vmax real; rmax real; tr jsonb;
  f0 real; f1 real; h0 real; h1 real;
  dur double precision;
begin
  select * into r from public.rides where id = p_ride for update;
  if not found or r.ended_at is not null then return; end if;
  select sum(public.dist_m(plat, plon, lat, lon)) filter (where plat is not null),
         max(v), max(rpm),
         jsonb_agg(jsonb_build_array(round(lat::numeric, 6), round(lon::numeric, 6), round(coalesce(v, 0)::numeric)) order by ts)
    into dist, vmax, rmax, tr
  from (select ts, lat, lon, rpm, coalesce(speed_kmh, gps_speed_kmh) as v,
               lag(lat) over w as plat, lag(lon) over w as plon
        from public.telemetry
        where device_id = r.device_id and ts between r.started_at and p_end and fix and lat is not null
        window w as (order by ts)) p;
  -- Carburant et heures : premier et dernier releve connus pendant la balade.
  select fuel_pct into f0 from public.telemetry where device_id = r.device_id and ts between r.started_at and p_end and fuel_pct is not null order by ts limit 1;
  select fuel_pct into f1 from public.telemetry where device_id = r.device_id and ts between r.started_at and p_end and fuel_pct is not null order by ts desc limit 1;
  select engine_hours into h0 from public.telemetry where device_id = r.device_id and ts between r.started_at and p_end and engine_hours is not null order by ts limit 1;
  select engine_hours into h1 from public.telemetry where device_id = r.device_id and ts between r.started_at and p_end and engine_hours is not null order by ts desc limit 1;
  dur := extract(epoch from p_end - r.started_at);
  if dur < 60 or coalesce(dist, 0) < 150 then
    delete from public.rides where id = p_ride;
    return;
  end if;
  update public.rides set ended_at = p_end, distance_m = dist, max_kmh = vmax, max_rpm = rmax,
    avg_kmh = case when dur > 0 then dist / dur * 3.6 end,
    fuel_start = f0, fuel_end = f1, hours_start = h0, hours_end = h1, track = tr
  where id = p_ride;
end;
$$;
revoke all on function public.ride_close(bigint, timestamptz) from public, anon, authenticated;

-- A chaque point GPS : sortie du cercle = debut, retour dedans = fin.
-- Marge de 10 m a la sortie pour que le GPS qui tremble au bord ne cree pas de balade.
create or replace function public.rides_on_point() returns trigger
  language plpgsql security definer set search_path = public as $$
declare
  dv public.devices;
  open_id bigint;
  d double precision;
  start_ts timestamptz;
begin
  select * into dv from public.devices where id = new.device_id;
  if dv.home_radius_m is null then return new; end if;
  d := public.dist_m(dv.home_lat, dv.home_lon, new.lat, new.lon);
  select id into open_id from public.rides where device_id = new.device_id and ended_at is null;
  if open_id is null and d > dv.home_radius_m + 10 then
    -- Le trace part du dernier point vu dans le cercle (le depart).
    select max(ts) into start_ts from public.telemetry
      where device_id = new.device_id and fix and ts < new.ts and ts > new.ts - interval '30 minutes';
    insert into public.rides (device_id, started_at) values (new.device_id, coalesce(start_ts, new.ts))
      on conflict do nothing;
  elsif open_id is not null and d <= dv.home_radius_m then
    perform public.ride_close(open_id, new.ts);
  end if;
  return new;
end;
$$;
drop trigger if exists rides_on_point on public.telemetry;
create trigger rides_on_point after insert on public.telemetry
  for each row when (new.fix and new.lat is not null) execute function public.rides_on_point();

-- Point de depart deplace ou retire : la balade en cours se termine au dernier point.
create or replace function public.rides_home_change() returns trigger
  language plpgsql security definer set search_path = public as $$
declare open_id bigint; last_ts timestamptz;
begin
  select id into open_id from public.rides where device_id = new.id and ended_at is null;
  if open_id is null then return new; end if;
  select max(ts) into last_ts from public.telemetry where device_id = new.id and fix;
  perform public.ride_close(open_id, coalesce(last_ts, now()));
  return new;
end;
$$;
drop trigger if exists rides_home_change on public.devices;
create trigger rides_home_change after update of home_lat, home_lon, home_radius_m on public.devices
  for each row when (old.home_lat is distinct from new.home_lat or old.home_lon is distinct from new.home_lon
                     or old.home_radius_m is distinct from new.home_radius_m)
  execute function public.rides_home_change();
