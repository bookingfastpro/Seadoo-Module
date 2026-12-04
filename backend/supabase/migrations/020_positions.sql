-- Positions chaque seconde : moteur tournant, le boitier releve sa position une fois
-- par seconde et l'envoie avec les releves de regime (toutes les ~4 s). Chaque position
-- est gardee ici : le trace des balades suit exactement le passage du jet-ski.
create table if not exists public.positions (
  id        bigint generated always as identity primary key,
  device_id text not null references public.devices (id) on delete cascade,
  ts        timestamptz not null,
  lat       double precision not null,
  lon       double precision not null,
  kmh       real,                                -- vitesse GPS
  rpm       real                                 -- regime au meme instant (si decode)
);
create index if not exists positions_device_ts on public.positions (device_id, ts);
create index if not exists positions_ts on public.positions (ts);
alter table public.positions enable row level security;
drop policy if exists "positions : lecture" on public.positions;
create policy "positions : lecture" on public.positions for select to authenticated
  using (public.sees_device(device_id));
grant select on public.positions to authenticated;
grant select, insert, delete on public.positions to service_role;

-- Le panel recoit aussi les positions en direct, avec les releves de regime.
alter table public.live_batches add column if not exists gps jsonb;   -- [[lat, lon, km/h, age ms], ...]

-- Debut de balade : dernier point vu dans le cercle, positions comprises.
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
    select max(ts) into start_ts from (
      select ts from public.telemetry where device_id = new.device_id and fix and ts < new.ts and ts > new.ts - interval '30 minutes'
      union all
      select ts from public.positions where device_id = new.device_id and ts < new.ts and ts > new.ts - interval '30 minutes') x;
    insert into public.rides (device_id, started_at) values (new.device_id, coalesce(start_ts, new.ts))
      on conflict do nothing;
  elsif open_id is not null and d <= dv.home_radius_m then
    perform public.ride_close(open_id, new.ts);
  end if;
  return new;
end;
$$;
drop trigger if exists rides_on_position on public.positions;
create trigger rides_on_position after insert on public.positions
  for each row execute function public.rides_on_point();

-- Fin de balade : trace et chiffres a partir des positions chaque seconde ; sinon (ancien
-- logiciel du boitier) a partir des points complets.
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
  from (select ts, lat, lon, rpm, v, lag(lat) over w as plat, lag(lon) over w as plon
        from (select ts, lat, lon, rpm, coalesce(speed_kmh, gps_speed_kmh) as v
              from public.telemetry
              where device_id = r.device_id and ts between r.started_at and p_end and fix and lat is not null
                and not exists (select 1 from public.positions q   -- positions chaque seconde : elles suffisent
                                where q.device_id = r.device_id and q.ts between r.started_at and p_end)
              union all
              select ts, lat, lon, rpm, kmh
              from public.positions
              where device_id = r.device_id and ts between r.started_at and p_end) u
        window w as (order by ts)) p;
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

-- Point de depart retire pendant une balade : fin au dernier point connu.
create or replace function public.rides_home_change() returns trigger
  language plpgsql security definer set search_path = public as $$
declare open_id bigint; last_ts timestamptz;
begin
  select id into open_id from public.rides where device_id = new.id and ended_at is null;
  if open_id is null then return new; end if;
  select max(ts) into last_ts from (
    select ts from public.telemetry where device_id = new.id and fix
    union all
    select ts from public.positions where device_id = new.id) x;
  perform public.ride_close(open_id, coalesce(last_ts, now()));
  return new;
end;
$$;
