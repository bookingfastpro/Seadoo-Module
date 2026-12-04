-- Mise a jour du firmware a distance (par la 4G).
-- Le tableau de bord depose le .bin dans le stockage prive « firmware » et renseigne
-- la cible ; le boitier la telecharge par morceaux via la fonction ingest, verifie
-- l'empreinte puis redemarre dessus.
-- Une version = l'empreinte (SHA-256 de l'ELF, 16 premiers caracteres) que esptool
-- grave dans chaque .bin : rien a numeroter a la main.
alter table public.devices add column if not exists fw_version text;          -- version qui tourne (rapportee par le boitier)
alter table public.devices add column if not exists fw_target  text;          -- version demandee
alter table public.devices add column if not exists fw_path    text;          -- chemin du .bin dans le stockage
alter table public.devices add column if not exists fw_size    integer;       -- taille du .bin (octets)
alter table public.devices add column if not exists fw_sum     text;          -- SHA-256 du .bin entier (controle d'integrite)
alter table public.devices add column if not exists fw_error   text;          -- dernier echec signale par le boitier
alter table public.devices add column if not exists fw_progress integer;      -- octets recus pendant le telechargement
alter table public.devices add column if not exists fw_requested_at timestamptz;

grant select (fw_version, fw_target, fw_path, fw_size, fw_sum, fw_error, fw_progress, fw_requested_at)
  on public.devices to authenticated;
grant update (fw_target, fw_path, fw_size, fw_sum, fw_error, fw_progress, fw_requested_at)
  on public.devices to authenticated;

-- Stockage prive : le .bin contient la cle du boitier, il ne doit jamais etre public.
insert into storage.buckets (id, name, public, file_size_limit)
values ('firmware', 'firmware', false, 2097152)
on conflict (id) do nothing;

drop policy if exists "firmware : depot" on storage.objects;
create policy "firmware : depot" on storage.objects for insert to authenticated
  with check (bucket_id = 'firmware');
drop policy if exists "firmware : lecture" on storage.objects;
create policy "firmware : lecture" on storage.objects for select to authenticated
  using (bucket_id = 'firmware');
drop policy if exists "firmware : remplacement" on storage.objects;
create policy "firmware : remplacement" on storage.objects for update to authenticated
  using (bucket_id = 'firmware') with check (bucket_id = 'firmware');
