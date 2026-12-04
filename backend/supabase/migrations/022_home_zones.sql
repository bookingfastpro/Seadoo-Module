-- Points de depart communs au compte : comme les zones interdites, ils valent pour
-- tous les modules du proprietaire, et il peut y en avoir plusieurs (un par ponton).
-- Une balade commence quand le jet-ski sort de tous les cercles de depart, et se
-- termine quand il entre dans l'un d'eux.
alter table public.zones add column if not exists kind text not null default 'forbidden';
alter table public.zones add column if not exists radius_m integer;
alter table public.zones drop constraint if exists zones_check;
alter table public.zones drop constraint if exists zones_points_check;   -- nom donne par Postgres en 021
alter table public.zones drop constraint if exists zones_kind_check;
alter table public.zones drop constraint if exists zones_shape;
alter table public.zones add constraint zones_shape check (
  jsonb_typeof(points) = 'array' and (
    (kind = 'forbidden' and jsonb_array_length(points) between 3 and 200)
    or (kind = 'home' and jsonb_array_length(points) = 1 and radius_m between 20 and 5000)));

-- Les points de depart deja poses sur un module deviennent ceux du compte.
insert into public.zones (owner_id, name, kind, points, radius_m)
select distinct on (d.owner_id, round(d.home_lat::numeric, 4), round(d.home_lon::numeric, 4))
       d.owner_id, 'Départ', 'home', jsonb_build_array(jsonb_build_array(d.home_lat, d.home_lon)), d.home_radius_m
from public.devices d
where d.owner_id is not null and d.home_radius_m is not null
  and not exists (select 1 from public.zones z where z.owner_id = d.owner_id and z.kind = 'home');
update public.devices set home_lat = null, home_lon = null, home_radius_m = null where home_radius_m is not null;
drop trigger if exists rides_home_change on public.devices;

-- Alertes : seulement les zones interdites.
create or replace function public.zones_on_point() returns trigger
  language plpgsql security definer set search_path = public as $$
declare
  dv public.devices;
  z public.zones;
  pr public.zone_presence;
  v real;
begin
  select * into dv from public.devices where id = new.device_id;
  if dv.owner_id is null then return new; end if;
  v := case when tg_table_name = 'positions' then (to_jsonb(new)->>'kmh')::real
            else coalesce((to_jsonb(new)->>'speed_kmh')::real, (to_jsonb(new)->>'gps_speed_kmh')::real) end;
  for z in select * from public.zones where owner_id = dv.owner_id and kind = 'forbidden' loop
    select * into pr from public.zone_presence where device_id = dv.id and zone_id = z.id;
    if public.point_in_zone(new.lat, new.lon, z.points) then
      if pr.device_id is null then
        insert into public.zone_presence (device_id, zone_id, entered_at, last_inside_at)
          values (dv.id, z.id, new.ts, new.ts);
        insert into public.alerts (device_id, ts, kind, message)
          values (dv.id, new.ts, 'zone_enter', dv.name || ' est entré dans la zone interdite « ' || z.name || ' »');
      else
        update public.zone_presence set last_inside_at = greatest(last_inside_at, new.ts)
          where device_id = dv.id and zone_id = z.id;
      end if;
      if z.limit_kmh is not null and v is not null and v > z.limit_kmh + 2
         and not coalesce(pr.speed_alerted, false) then
        update public.zone_presence set speed_alerted = true where device_id = dv.id and zone_id = z.id;
        insert into public.alerts (device_id, ts, kind, message)
          values (dv.id, new.ts, 'zone_speed', dv.name || ' roule à ' || round(v) || ' km/h dans la zone « '
                  || z.name || ' » (limite ' || z.limit_kmh || ' km/h)');
      end if;
    elsif pr.device_id is not null and new.ts - pr.last_inside_at > interval '10 seconds' then
      delete from public.zone_presence where device_id = dv.id and zone_id = z.id;
      insert into public.alerts (device_id, ts, kind, message)
        values (dv.id, new.ts, 'zone_exit', dv.name || ' est sorti de la zone interdite « ' || z.name || ' »');
    end if;
  end loop;
  return new;
end;
$$;

-- Balades : depart = sortie de tous les cercles de depart du compte (marge de 10 m),
-- fin = entree dans l'un d'eux.
create or replace function public.rides_on_point() returns trigger
  language plpgsql security definer set search_path = public as $$
declare
  dv public.devices;
  open_id bigint;
  homes int;
  inside boolean;
  outside boolean;
  start_ts timestamptz;
begin
  select * into dv from public.devices where id = new.device_id;
  if dv.owner_id is null then return new; end if;
  select count(*),
         bool_or(public.dist_m((points->0->>0)::double precision, (points->0->>1)::double precision, new.lat, new.lon) <= radius_m),
         bool_and(public.dist_m((points->0->>0)::double precision, (points->0->>1)::double precision, new.lat, new.lon) > radius_m + 10)
    into homes, inside, outside
  from public.zones where owner_id = dv.owner_id and kind = 'home';
  if homes = 0 then return new; end if;
  select id into open_id from public.rides where device_id = new.device_id and ended_at is null;
  if open_id is null and outside then
    select max(ts) into start_ts from (
      select ts from public.telemetry where device_id = new.device_id and fix and ts < new.ts and ts > new.ts - interval '30 minutes'
      union all
      select ts from public.positions where device_id = new.device_id and ts < new.ts and ts > new.ts - interval '30 minutes') x;
    insert into public.rides (device_id, started_at) values (new.device_id, coalesce(start_ts, new.ts))
      on conflict do nothing;
  elsif open_id is not null and inside then
    perform public.ride_close(open_id, new.ts);
  end if;
  return new;
end;
$$;

-- Dernier point de depart retire : les balades en cours se terminent au dernier point.
create or replace function public.rides_homes_change() returns trigger
  language plpgsql security definer set search_path = public as $$
declare r record; last_ts timestamptz;
begin
  if old.kind <> 'home' then return null; end if;
  if exists (select 1 from public.zones where owner_id = old.owner_id and kind = 'home') then return null; end if;
  for r in select ri.id, ri.device_id from public.rides ri join public.devices d on d.id = ri.device_id
           where d.owner_id = old.owner_id and ri.ended_at is null loop
    select max(ts) into last_ts from (
      select ts from public.telemetry where device_id = r.device_id and fix
      union all
      select ts from public.positions where device_id = r.device_id) x;
    perform public.ride_close(r.id, coalesce(last_ts, now()));
  end loop;
  return null;
end;
$$;
drop trigger if exists rides_homes_change on public.zones;
create trigger rides_homes_change after delete on public.zones
  for each row execute function public.rides_homes_change();
