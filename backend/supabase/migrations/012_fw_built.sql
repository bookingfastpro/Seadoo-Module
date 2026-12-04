-- Date de compilation du logiciel qui tourne sur le boitier (« Dec  4 2026 17:05:12 »),
-- pour que le panel previenne avant d'installer une version plus ancienne.
alter table public.devices add column if not exists fw_built text;
grant select (fw_built) on public.devices to authenticated;
