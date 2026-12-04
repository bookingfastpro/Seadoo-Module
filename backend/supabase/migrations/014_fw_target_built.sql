-- Date de compilation du logiciel envoye en mise a jour : le serveur ne propose jamais
-- au boitier une version plus ancienne que celle qui tourne deja (installee en USB, par ex.).
alter table public.devices add column if not exists fw_target_built text;
grant select (fw_target_built) on public.devices to authenticated;
grant update (fw_target_built) on public.devices to authenticated;
