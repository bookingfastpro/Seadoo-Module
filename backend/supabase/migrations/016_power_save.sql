-- Economie de batterie (bouton du panel) : a l'arret, le boitier eteint son modem et
-- dort profondement (reveil toutes les 30 min seulement) au lieu de rester en veille
-- connectee. L'accu tient des mois, mais le demarrage du jet-ski n'est plus vu tout de suite.
alter table public.devices add column if not exists power_save boolean not null default false;
grant select (power_save) on public.devices to authenticated;
grant update (power_save) on public.devices to authenticated;
