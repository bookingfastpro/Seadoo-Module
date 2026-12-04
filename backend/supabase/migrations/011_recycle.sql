-- Atelier : recycler un boitier repris a un client (case « Boitier recycle »).
-- Reserve au super-admin : un boitier ne doit jamais pouvoir quitter le compte de son
-- proprietaire simplement en le branchant a un PC (antivol).
-- Le module est supprime avec tout son historique ; apres l'effacement de sa memoire,
-- le boitier s'enregistre comme un neuf (nouvelle cle, nouveau code d'appairage).
create or replace function public.recycle_device(p_serial text) returns jsonb
  language plpgsql security definer set search_path = public as $$
declare d public.devices;
begin
  if not public.is_admin() then raise exception 'Réservé au super-admin'; end if;
  select * into d from public.devices where serial = upper(trim(p_serial));
  if not found then return jsonb_build_object('ok', true, 'deleted', false); end if;
  delete from public.devices where id = d.id;   -- points, alertes, etapes : supprimes en cascade
  return jsonb_build_object('ok', true, 'deleted', true, 'id', d.id, 'name', d.name);
end;
$$;
revoke all on function public.recycle_device(text) from public, anon;
grant execute on function public.recycle_device(text) to authenticated;
