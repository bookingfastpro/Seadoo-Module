-- Position approximative par l'antenne 4G, quand le GPS ne capte pas (interieur).
-- Le boitier envoie l'identifiant de son antenne ; la fonction ingest le traduit
-- en position via une base publique d'antennes (BeaconDB) et garde le resultat
-- tant que l'antenne ne change pas.
alter table public.telemetry add column if not exists cell_lat double precision;
alter table public.telemetry add column if not exists cell_lon double precision;
alter table public.telemetry add column if not exists cell_acc integer;          -- rayon d'incertitude (m)

alter table public.devices add column if not exists last_cell_key text;          -- radio:mcc:mnc:lac:cid
alter table public.devices add column if not exists last_cell_lat double precision;
alter table public.devices add column if not exists last_cell_lon double precision;
alter table public.devices add column if not exists last_cell_acc integer;
alter table public.devices add column if not exists last_cell_at  timestamptz;

grant select (last_cell_lat, last_cell_lon, last_cell_acc, last_cell_at) on public.devices to authenticated;
