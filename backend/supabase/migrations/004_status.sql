-- Etat detaille du boitier, affiche dans le tableau de bord :
-- GPS (satellites), 4G (operateur), bus CAN (trames, erreurs, pertes), temps de marche.
alter table public.telemetry add column if not exists gps_sats      smallint;  -- satellites utilises
alter table public.telemetry add column if not exists gps_sats_view smallint;  -- satellites visibles
alter table public.telemetry add column if not exists operator      text;      -- operateur 4G
alter table public.telemetry add column if not exists can_errors    bigint;    -- erreurs bus CAN
alter table public.telemetry add column if not exists can_missed    bigint;    -- trames perdues (file pleine)
alter table public.telemetry add column if not exists uptime_s      bigint;    -- secondes depuis le demarrage
