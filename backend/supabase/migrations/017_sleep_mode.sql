-- Comportement du boitier a l'arret, choisi dans le panel :
--   connected : Reactif     - 4G en veille connectee, demarrage du jet-ski vu en ~5 s
--   watch     : Stockage    - 4G eteinte, ecoute du bus : demarrage vu en ~40-60 s
--   deep      : Hibernation - 4G eteinte, sommeil profond : demarrage vu au reveil (30 min)
alter table public.devices add column if not exists sleep_mode text not null default 'connected'
  check (sleep_mode in ('connected', 'watch', 'deep'));
update public.devices set sleep_mode = 'deep' where power_save and sleep_mode = 'connected';
grant select (sleep_mode) on public.devices to authenticated;
grant update (sleep_mode) on public.devices to authenticated;
