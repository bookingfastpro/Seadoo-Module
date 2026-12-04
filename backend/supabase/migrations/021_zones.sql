-- Zones interdites : le proprietaire les dessine point par point sur la carte du panel.
-- Elles valent pour tous ses modules. Entree d'un jet-ski dans une zone = alerte ;
-- vitesse au-dessus de la limite de la zone = alerte. (La limitation automatique de la
-- vitesse viendra quand la commande de bridage du calculateur sera capturee : docs/08.)
create table if not exists public.zones (
  id         bigint generated always as identity primary key,
  owner_id   uuid not null default auth.uid() references auth.users (id) on delete cascade,
  name       text not null check (length(trim(name)) between 1 and 40),
  points     jsonb not null,                  -- [[lat, lon], ...] (3 points ou plus)
  limit_kmh  integer check (limit_kmh is null or limit_kmh between 3 and 120),
  created_at timestamptz not null default now(),
  check (jsonb_typeof(points) = 'array' and jsonb_array_length(points) between 3 and 200)
);
create index if not exists zones_owner on public.zones (owner_id);
alter table public.zones enable row level security;

-- Voit les zones d'un proprietaire : lui-meme, le super-admin, ou un membre de son equipe.
create or replace function public.sees_owner(p_owner uuid) returns boolean
  language sql security definer stable set search_path = public as $$
  select p_owner = auth.uid() or public.is_admin()
      or exists (select 1 from public.device_members m join public.devices d on d.id = m.device_id
                 where m.user_id = auth.uid() and d.owner_id = p_owner);
$$;
revoke all on function public.sees_owner(uuid) from public, anon;
grant execute on function public.sees_owner(uuid) to authenticated;

drop policy if exists "zones : lecture" on public.zones;
drop policy if exists "zones : creation" on public.zones;
drop policy if exists "zones : reglage" on public.zones;
drop policy if exists "zones : suppression" on public.zones;
create policy "zones : lecture" on public.zones for select to authenticated using (public.sees_owner(owner_id));
create policy "zones : creation" on public.zones for insert to authenticated with check (owner_id = auth.uid());
create policy "zones : reglage" on public.zones for update to authenticated
  using (owner_id = auth.uid() or public.is_admin()) with check (owner_id = auth.uid() or public.is_admin());
create policy "zones : suppression" on public.zones for delete to authenticated using (owner_id = auth.uid() or public.is_admin());
grant select, insert, update, delete on public.zones to authenticated;
grant all on public.zones to service_role;

-- Qui est dans quelle zone (pour n'alerter qu'a l'entree, pas a chaque point).
create table if not exists public.zone_presence (
  device_id      text not null references public.devices (id) on delete cascade,
  zone_id        bigint not null references public.zones (id) on delete cascade,
  entered_at     timestamptz not null,
  last_inside_at timestamptz not null,
  speed_alerted  boolean not null default false,
  primary key (device_id, zone_id)
);
alter table public.zone_presence enable row level security;   -- usage interne seulement

-- Point dans un polygone (methode du rayon). Assez precis a l'echelle d'un plan d'eau.
create or replace function public.point_in_zone(p_lat double precision, p_lon double precision, p_pts jsonb)
  returns boolean language plpgsql immutable as $$
declare
  n int := jsonb_array_length(p_pts);
  i int; j int := n - 1;
  yi double precision; xi double precision; yj double precision; xj double precision;
  inside boolean := false;
begin
  for i in 0 .. n - 1 loop
    yi := (p_pts->i->>0)::double precision; xi := (p_pts->i->>1)::double precision;
    yj := (p_pts->j->>0)::double precision; xj := (p_pts->j->>1)::double precision;
    if ((yi > p_lat) <> (yj > p_lat)) and (p_lon < (xj - xi) * (p_lat - yi) / (yj - yi) + xi) then
      inside := not inside;
    end if;
    j := i;
  end loop;
  return inside;
end;
$$;

-- A chaque position : entree dans une zone, vitesse trop haute dedans, sortie.
-- Sortie seulement apres 10 s dehors (le GPS qui tremble au bord ne cree pas d'alertes).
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
  for z in select * from public.zones where owner_id = dv.owner_id loop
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
drop trigger if exists zones_on_position on public.positions;
create trigger zones_on_position after insert on public.positions
  for each row execute function public.zones_on_point();
drop trigger if exists zones_on_telemetry on public.telemetry;
create trigger zones_on_telemetry after insert on public.telemetry
  for each row when (new.fix and new.lat is not null) execute function public.zones_on_point();

-- Les modules recoivent les zones en direct dans le panel.
do $$ begin
  alter publication supabase_realtime add table public.zones;
exception when duplicate_object then null; end $$;
