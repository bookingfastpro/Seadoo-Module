-- Panel en direct : chaque nouveau point et chaque alerte sont pousses au tableau de bord
-- (Supabase Realtime), au lieu de recharger toutes les donnees en boucle.
-- Les droits (RLS) s'appliquent : chaque compte ne recoit que ses propres modules.
do $$ begin
  alter publication supabase_realtime add table public.telemetry;
exception when duplicate_object then null; end $$;
do $$ begin
  alter publication supabase_realtime add table public.alerts;
exception when duplicate_object then null; end $$;
