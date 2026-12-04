-- Comptes clients : chaque module appartient a un compte, qui peut en avoir plusieurs.
--
-- Un boitier neuf s'enregistre tout seul a son premier contact 4G (fonction ingest) :
-- numero de serie tire de sa puce (NX-XXXXXXXX), cle et code d'appairage tires au sort
-- a son premier demarrage. Le code est imprime sur l'etiquette du boitier ; le serveur
-- n'en garde que l'empreinte. Le client relie le module a son compte avec le numero
-- de serie + le code, et choisit son vehicule dans le catalogue : le decodage du
-- modele est alors envoye au boitier (meme logiciel pour tous les boitiers).

-- ---------- Modules ----------
alter table public.devices add column if not exists owner_id uuid references auth.users (id) on delete set null;
alter table public.devices add column if not exists serial text unique;          -- NX-XXXXXXXX
alter table public.devices add column if not exists claim_hash text;             -- sha256 du code d'appairage
alter table public.devices add column if not exists claim_failures integer not null default 0;
alter table public.devices add column if not exists claimed_at timestamptz;
alter table public.devices add column if not exists created_at timestamptz not null default now();
create index if not exists devices_owner on public.devices (owner_id);

grant select (owner_id, serial, claimed_at, created_at) on public.devices to authenticated;

-- ---------- Catalogue : decodage CAN de chaque modele ----------
-- signals : meme format que devices.signals. Un modele n'est propose aux clients que
-- s'il est actif ET qu'il a un decodage (= compatible).
alter table public.vehicle_models add column if not exists signals jsonb;

update public.vehicle_models set signals = '[
  {"n": "rpm",          "id": 258, "s": 0, "l": 2, "be": true, "k": 0.25,         "o": 0},
  {"n": "engine_hours", "id": 834, "s": 6, "l": 2, "be": true, "k": 0.0166666667, "o": 0},
  {"n": "batt_v",       "id": 834, "s": 4, "l": 1, "be": true, "k": 0.1,          "o": 0}
]'::jsonb where id = 'seadoo-gtx-2023' and signals is null;

-- ---------- Super-admin ----------
-- Le premier compte cree devient super-admin (il voit tous les modules et le catalogue).
insert into public.admins (user_id)
select id from auth.users order by created_at limit 1
on conflict do nothing;

-- Le module existant (avant les comptes) revient au super-admin.
update public.devices set owner_id = (select user_id from public.admins limit 1), claimed_at = now()
where owner_id is null and serial is null;

-- ---------- Qui voit quoi ----------
create or replace function public.owns_device(p_id text) returns boolean
  language sql security definer stable set search_path = public as $$
  select exists (select 1 from public.devices d
                 where d.id = p_id and (d.owner_id = auth.uid() or public.is_admin()));
$$;

drop policy if exists "lecture devices" on public.devices;
drop policy if exists "reglage devices" on public.devices;
create policy "modules : lecture" on public.devices for select to authenticated
  using (owner_id = auth.uid() or public.is_admin());
create policy "modules : reglage" on public.devices for update to authenticated
  using (owner_id = auth.uid() or public.is_admin())
  with check (owner_id = auth.uid() or public.is_admin());

drop policy if exists "lecture telemetry" on public.telemetry;
create policy "points : lecture" on public.telemetry for select to authenticated
  using (public.owns_device(device_id));

drop policy if exists "lecture alerts" on public.alerts;
create policy "alertes : lecture" on public.alerts for select to authenticated
  using (public.owns_device(device_id));

drop policy if exists "assistant decodage" on public.decode_steps;
create policy "assistant decodage" on public.decode_steps for all to authenticated
  using (public.owns_device(device_id)) with check (public.owns_device(device_id));

-- Les demandes de contact de la page d'accueil : super-admin seulement.
drop policy if exists "comptes : lecture" on public.leads;
drop policy if exists "comptes : suivi" on public.leads;
create policy "admin : lecture" on public.leads for select to authenticated using (public.is_admin());
create policy "admin : suivi" on public.leads for update to authenticated
  using (public.is_admin()) with check (public.is_admin());

-- Fichiers de mise a jour : uniquement pour ses propres modules (dossier = id du module).
drop policy if exists "firmware : depot" on storage.objects;
drop policy if exists "firmware : lecture" on storage.objects;
drop policy if exists "firmware : remplacement" on storage.objects;
create policy "firmware : depot" on storage.objects for insert to authenticated
  with check (bucket_id = 'firmware' and public.owns_device(split_part(name, '/', 1)));
create policy "firmware : lecture" on storage.objects for select to authenticated
  using (bucket_id = 'firmware' and public.owns_device(split_part(name, '/', 1)));
create policy "firmware : remplacement" on storage.objects for update to authenticated
  using (bucket_id = 'firmware' and public.owns_device(split_part(name, '/', 1)))
  with check (bucket_id = 'firmware' and public.owns_device(split_part(name, '/', 1)));

-- ---------- Actions des clients ----------
-- Appliquer le vehicule du catalogue a un module (decodage envoye au boitier).
create or replace function public.apply_vehicle(p_device text, p_model text) returns void
  language plpgsql security definer set search_path = public as $$
declare m public.vehicle_models;
begin
  select * into m from public.vehicle_models
  where id = p_model and ((enabled and signals is not null) or public.is_admin());
  if not found then raise exception 'Modèle non compatible'; end if;
  update public.devices set
    vehicle_model_id = m.id, vehicle_type = m.type,
    vehicle_make = m.make, vehicle_model = m.model, vehicle_year = m.year,
    signals = coalesce(m.signals, signals),
    signals_ver = case when m.signals is null then signals_ver else signals_ver + 1 end
  where id = p_device;
end;
$$;

-- Relier un module a son compte : numero de serie + code de l'etiquette.
-- Renvoie {ok, id} ou {ok:false, error} (pas d'exception : l'echec doit etre compte).
create or replace function public.claim_device(p_serial text, p_code text, p_name text, p_model text)
  returns jsonb language plpgsql security definer set search_path = public, extensions as $$
declare
  d public.devices;
  code text := upper(regexp_replace(coalesce(p_code, ''), '[^A-Za-z0-9]', '', 'g'));
begin
  if auth.uid() is null then return jsonb_build_object('ok', false, 'error', 'Connexion requise'); end if;
  select * into d from public.devices
  where serial = upper(regexp_replace(trim(coalesce(p_serial, '')), '\s', '', 'g')) for update;
  if not found then
    return jsonb_build_object('ok', false, 'error',
      'Numéro de série inconnu. Le boîtier doit d''abord s''allumer une fois avec la 4G (quelques minutes), puis réessaie.');
  end if;
  if d.owner_id = auth.uid() then return jsonb_build_object('ok', false, 'error', 'Ce module est déjà sur ton compte'); end if;
  if d.owner_id is not null then return jsonb_build_object('ok', false, 'error', 'Ce module est déjà relié à un autre compte'); end if;
  if d.claim_failures >= 10 then
    return jsonb_build_object('ok', false, 'error', 'Trop d''essais avec un mauvais code : contacte le support');
  end if;
  if d.claim_hash is null or d.claim_hash <> encode(digest(code, 'sha256'), 'hex') then
    update public.devices set claim_failures = claim_failures + 1 where id = d.id;
    return jsonb_build_object('ok', false, 'error', 'Code d''appairage incorrect (il est sur l''étiquette du boîtier)');
  end if;
  if not exists (select 1 from public.vehicle_models
                 where id = p_model and ((enabled and signals is not null) or public.is_admin())) then
    return jsonb_build_object('ok', false, 'error', 'Modèle non compatible');
  end if;
  update public.devices set owner_id = auth.uid(), claimed_at = now(), claim_failures = 0,
    name = coalesce(nullif(left(trim(coalesce(p_name, '')), 40), ''), serial)
  where id = d.id;
  perform public.apply_vehicle(d.id, p_model);
  return jsonb_build_object('ok', true, 'id', d.id);
end;
$$;

-- Changer le vehicule d'un de ses modules.
create or replace function public.set_vehicle(p_device text, p_model text) returns void
  language plpgsql security definer set search_path = public as $$
begin
  if not public.owns_device(p_device) then raise exception 'Module introuvable'; end if;
  perform public.apply_vehicle(p_device, p_model);
end;
$$;

-- Retirer un module de son compte (vente, changement de proprietaire) : l'historique
-- est efface et les consignes remises a zero ; le module pourra etre relie a un autre compte.
create or replace function public.release_device(p_device text) returns void
  language plpgsql security definer set search_path = public as $$
begin
  if not public.owns_device(p_device) then raise exception 'Module introuvable'; end if;
  delete from public.telemetry where device_id = p_device;
  delete from public.alerts where device_id = p_device;
  delete from public.decode_steps where device_id = p_device;
  update public.devices set owner_id = null, claimed_at = null, name = coalesce(serial, id),
    start_inhibit = false, speed_limit = false, mode = 'tracker', decode_active = false,
    geofence_lat = null, geofence_lon = null, geofence_radius_m = null, outside_geofence = false
  where id = p_device;
end;
$$;

revoke all on function public.apply_vehicle(text, text) from public, anon, authenticated;
revoke all on function public.claim_device(text, text, text, text) from public, anon;
revoke all on function public.set_vehicle(text, text) from public, anon;
revoke all on function public.release_device(text) from public, anon;
revoke all on function public.owns_device(text) from public, anon;
grant execute on function public.claim_device(text, text, text, text) to authenticated;
grant execute on function public.set_vehicle(text, text) to authenticated;
grant execute on function public.release_device(text) to authenticated;
grant execute on function public.owns_device(text) to authenticated;
grant execute on function public.is_admin() to authenticated;
