-- Demandes de contact envoyees depuis la page d'accueil (formulaire « Demander une demo »).
-- Les visiteurs peuvent seulement AJOUTER une demande ; seuls les comptes connectes
-- (toi, dans Supabase ou plus tard dans le tableau de bord) peuvent les lire.
create table if not exists public.leads (
  id          uuid primary key default gen_random_uuid(),
  created_at  timestamptz not null default now(),
  profile     text not null check (profile in ('loueur', 'particulier')),
  name        text not null check (char_length(name) between 1 and 120),
  email       text not null check (char_length(email) between 3 and 200 and email like '%@%.%'),
  phone       text check (char_length(phone) <= 40),
  fleet_size  integer check (fleet_size between 1 and 500),
  message     text check (char_length(message) <= 2000),
  handled     boolean not null default false
);

alter table public.leads enable row level security;
create policy "visiteurs : ajout seulement" on public.leads for insert to anon, authenticated with check (handled = false);
create policy "comptes : lecture" on public.leads for select to authenticated using (true);
create policy "comptes : suivi" on public.leads for update to authenticated using (true) with check (true);

grant insert (profile, name, email, phone, fleet_size, message) on public.leads to anon, authenticated;
grant select, update (handled) on public.leads to authenticated;
grant all on public.leads to service_role;
