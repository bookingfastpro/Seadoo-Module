// Fonction Supabase "team" : le proprietaire d'un module ajoute un membre a son equipe.
// A deployer AVEC verification JWT (appelee depuis le panel, utilisateur connecte).
// Corps : { email, password, role: "viewer" | "operator", devices: [id...] }
// - pas de compte avec cet e-mail : il est cree (e-mail confirme, mot de passe choisi
//   par le proprietaire, a transmettre au membre) ;
// - compte existant : il recoit simplement l'acces (son mot de passe ne change pas).
import { createClient } from "npm:@supabase/supabase-js@2";

const admin = createClient(
  Deno.env.get("SUPABASE_URL")!,
  Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
);

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers": "authorization, x-client-info, apikey, content-type",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
};
const json = (obj: unknown, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { ...CORS, "Content-Type": "application/json" } });
const fail = (error: string) => json({ ok: false, error });

Deno.serve(async (req) => {
  if (req.method === "OPTIONS") return new Response("ok", { headers: CORS });
  if (req.method !== "POST") return fail("Méthode non permise");

  let body: { email?: string; password?: string; role?: string; devices?: string[]; access_token?: string };
  try { body = await req.json(); } catch { return fail("Requête illisible"); }

  // Session de l'utilisateur : dans l'en-tete Authorization, ou dans le corps (avec les
  // nouvelles cles « publishable », la passerelle ne transmet pas toujours l'en-tete).
  const header = (req.headers.get("Authorization") || "").replace(/^Bearer\s+/i, "");
  const token = typeof body.access_token === "string" && body.access_token ? body.access_token : header;
  const { data: who } = token ? await admin.auth.getUser(token) : { data: null };
  const owner = who?.user;
  if (!owner) return json({ ok: false, error: "Connexion requise" }, 401);
  const email = String(body.email || "").trim().toLowerCase();
  const password = String(body.password || "");
  const role = body.role === "operator" ? "operator" : "viewer";
  const devices = Array.isArray(body.devices) ? [...new Set(body.devices.map(String))] : [];

  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) return fail("Adresse e-mail invalide");
  if (!devices.length) return fail("Choisis au moins un module à partager");
  if (email === (owner.email || "").toLowerCase()) return fail("C’est ton propre compte");

  // Seulement ses propres modules.
  const { data: mine, error: e1 } = await admin.from("devices").select("id")
    .in("id", devices).eq("owner_id", owner.id);
  if (e1) return fail(e1.message);
  if ((mine || []).length !== devices.length) return fail("Module introuvable");

  // Compte existant ou nouveau.
  const { data: found, error: e2 } = await admin.rpc("user_id_by_email", { p_email: email });
  if (e2) return fail(e2.message);
  let userId = found as string | null;
  let created = false;
  if (!userId) {
    if (password.length < 8) return fail("Mot de passe : 8 caractères minimum");
    const { data: nu, error: e3 } = await admin.auth.admin.createUser({
      email, password, email_confirm: true,
      user_metadata: { invited_by: owner.id },
    });
    if (e3 || !nu?.user) return fail(e3?.message || "Création du compte impossible");
    userId = nu.user.id;
    created = true;
  }

  const rows = devices.map((id) => ({ device_id: id, user_id: userId, role, added_by: owner.id }));
  const { error: e4 } = await admin.from("device_members").upsert(rows, { onConflict: "device_id,user_id" });
  if (e4) return fail(e4.message);
  return json({ ok: true, created, user_id: userId });
});
