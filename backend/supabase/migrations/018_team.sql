-- Equipe : le proprietaire d'un module le partage avec des membres de son equipe.
-- Il cree leur compte depuis le panel (fonction « team ») et choisit, pour chacun,
-- les modules partages et le role :
--   viewer   : Consultation - voit la carte, les donnees et les alertes
--   operator : Pilotage     - peut aussi utiliser les commandes (demarrage, zone,
--                             mode a l'arret, bridage, anti-collision)
-- Restent au proprietaire : vehicule, retrait du module, equipe. Au super-admin :
-- decodage du bus CAN et mise a jour du logiciel.
create table if not exists public.device_members (
  device_id text not null references public.devices (id) on delete cascade,
  user_id uuid not null references auth.users (id) on delete cascade,
  role text not null default 'viewer' check (role in ('viewer', 'operator')),
  added_by uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now(),
  primary key (device_id, user_id)
);
create index if not exists device_members_user on public.device_members (user_id);
alter table public.device_members enable row level security;

-- ---------- Qui voit, qui pilote ----------
create or replace function public.sees_device(p_id text) returns boolean
  language sql security definer stable set search_path = public as $$
  select public.owns_device(p_id)
      or exists (select 1 from public.device_members m where m.device_id = p_id and m.user_id = auth.uid());
$$;
create or replace function public.drives_device(p_id text) returns boolean
  language sql security definer stable set search_path = public as $$
  select public.owns_device(p_id)
      or exists (select 1 from public.device_members m
                 where m.device_id = p_id and m.user_id = auth.uid() and m.role = 'operator');
$$;
revoke all on function public.sees_device(text) from public, anon;
revoke all on function public.drives_device(text) from public, anon;
grant execute on function public.sees_device(text) to authenticated;
grant execute on function public.drives_device(text) to authenticated;

drop policy if exists "membres : lecture" on public.device_members;
create policy "membres : lecture" on public.device_members for select to authenticated
  using (user_id = auth.uid() or public.owns_device(device_id));
grant select on public.device_members to authenticated;
grant all on public.device_members to service_role;

drop policy if exists "modules : lecture" on public.devices;
drop policy if exists "modules : reglage" on public.devices;
create policy "modules : lecture" on public.devices for select to authenticated
  using (public.sees_device(id));
create policy "modules : reglage" on public.devices for update to authenticated
  using (public.drives_device(id)) with check (public.drives_device(id));

drop policy if exists "points : lecture" on public.telemetry;
create policy "points : lecture" on public.telemetry for select to authenticated
  using (public.sees_device(device_id));
drop policy if exists "alertes : lecture" on public.alerts;
create policy "alertes : lecture" on public.alerts for select to authenticated
  using (public.sees_device(device_id));
drop policy if exists "direct : lecture" on public.live_batches;
create policy "direct : lecture" on public.live_batches for select to authenticated
  using (public.sees_device(device_id));

-- Un membre « Pilotage » ne touche qu'aux commandes, pas au reste du module.
create or replace function public.devices_member_guard() returns trigger
  language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null or public.owns_device(old.id) then return new; end if;
  if (to_jsonb(new) - array['start_inhibit', 'speed_limit', 'sleep_mode', 'power_save',
        'geofence_lat', 'geofence_lon', 'geofence_radius_m', 'collision_radius_m'])
     is distinct from
     (to_jsonb(old) - array['start_inhibit', 'speed_limit', 'sleep_mode', 'power_save',
        'geofence_lat', 'geofence_lon', 'geofence_radius_m', 'collision_radius_m']) then
    raise exception 'Réservé au propriétaire du module';
  end if;
  return new;
end;
$$;
drop trigger if exists devices_member_guard on public.devices;
create trigger devices_member_guard before update on public.devices
  for each row execute function public.devices_member_guard();

-- Module retire, revendu ou recycle : le partage s'arrete.
create or replace function public.devices_owner_change() returns trigger
  language plpgsql security definer set search_path = public as $$
begin
  if new.owner_id is distinct from old.owner_id then
    delete from public.device_members where device_id = new.id;
  end if;
  return new;
end;
$$;
drop trigger if exists devices_owner_change on public.devices;
create trigger devices_owner_change after update of owner_id on public.devices
  for each row execute function public.devices_owner_change();

-- ---------- Gestion de l'equipe (proprietaire) ----------
-- Membres de mes modules : [{user_id, email, role, devices: [id...]}]
create or replace function public.team_list() returns jsonb
  language sql security definer stable set search_path = public as $$
  select coalesce(jsonb_agg(x order by x->>'email'), '[]'::jsonb) from (
    select jsonb_build_object('user_id', m.user_id, 'email', u.email,
             'role', max(m.role), 'devices', jsonb_agg(m.device_id order by m.device_id)) as x
    from public.device_members m
    join public.devices d on d.id = m.device_id and d.owner_id = auth.uid()
    join auth.users u on u.id = m.user_id
    group by m.user_id, u.email
  ) t;
$$;

-- Modules partages avec un membre et son role (liste vide = retire de l'equipe).
create or replace function public.team_set(p_user uuid, p_devices text[], p_role text) returns void
  language plpgsql security definer set search_path = public as $$
begin
  if auth.uid() is null then raise exception 'Connexion requise'; end if;
  if p_user = auth.uid() then raise exception 'Tu es déjà propriétaire de ces modules'; end if;
  if p_role not in ('viewer', 'operator') then raise exception 'Rôle inconnu'; end if;
  if exists (select 1 from unnest(coalesce(p_devices, '{}')) x
             where not exists (select 1 from public.devices d where d.id = x and d.owner_id = auth.uid())) then
    raise exception 'Module introuvable';
  end if;
  delete from public.device_members m using public.devices d
  where m.user_id = p_user and d.id = m.device_id and d.owner_id = auth.uid()
    and not (m.device_id = any (coalesce(p_devices, '{}')));
  insert into public.device_members (device_id, user_id, role, added_by)
  select x, p_user, p_role, auth.uid() from unnest(coalesce(p_devices, '{}')) x
  on conflict (device_id, user_id) do update set role = excluded.role;
end;
$$;

-- Un membre quitte un module partage avec lui.
create or replace function public.team_leave(p_device text) returns void
  language sql security definer set search_path = public as $$
  delete from public.device_members where device_id = p_device and user_id = auth.uid();
$$;

-- Pour la fonction « team » : compte existant avec cet e-mail ?
create or replace function public.user_id_by_email(p_email text) returns uuid
  language sql security definer stable set search_path = public as $$
  select id from auth.users where lower(email) = lower(trim(p_email)) limit 1;
$$;

revoke all on function public.team_list() from public, anon;
revoke all on function public.team_set(uuid, text[], text) from public, anon;
revoke all on function public.team_leave(text) from public, anon;
revoke all on function public.user_id_by_email(text) from public, anon, authenticated;
grant execute on function public.team_list() to authenticated;
grant execute on function public.team_set(uuid, text[], text) to authenticated;
grant execute on function public.team_leave(text) to authenticated;
grant execute on function public.user_id_by_email(text) to service_role;
grant select (owner_id) on public.devices to authenticated;
