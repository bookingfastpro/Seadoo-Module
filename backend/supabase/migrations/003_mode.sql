-- Mode de fonctionnement du boitier, pilotable depuis le tableau de bord.
--   mode         : mode VOULU (choisi dans le tableau de bord)
--   current_mode : mode dans lequel le boitier tourne REELLEMENT (dernier contact)
-- Le boitier lit "mode" dans la reponse de la fonction ingest, l'enregistre et
-- redemarre dans ce mode s'il est different.
alter table public.devices add column if not exists mode text not null default 'tracker'
  check (mode in ('tracker', 'sniffer'));
alter table public.devices add column if not exists current_mode text;

-- En mode sniffer, le boitier envoie un signe de vie avec le nombre de trames CAN vues.
alter table public.telemetry add column if not exists mode text;
alter table public.telemetry add column if not exists can_frames bigint;

grant select (mode, current_mode) on public.devices to authenticated;
grant update (mode) on public.devices to authenticated;
