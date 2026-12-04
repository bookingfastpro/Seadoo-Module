-- Accu 18650 du boitier : c'est lui qui fait vivre le boitier contact coupe.
-- S'il meurt, le boitier ne demarre plus sur la prise du jet-ski (la 4G ne se lance pas).
alter table public.telemetry add column if not exists box_batt_v   real;   -- tension de l'accu du boitier (V)
alter table public.telemetry add column if not exists reset_reason text;   -- raison du dernier demarrage

-- Etat « accu faible » memorise pour n'alerter qu'au franchissement du seuil.
alter table public.devices add column if not exists box_batt_low boolean not null default false;
grant select (box_batt_low) on public.devices to authenticated;
