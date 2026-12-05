// Fonction Supabase "ingest" : recoit les points envoyes par les boitiers.
// A deployer SANS verification JWT (le boitier s'authentifie par sa cle).
// Reponse = consignes pour le boitier.
import { createClient } from "npm:@supabase/supabase-js@2";

const supabase = createClient(
  Deno.env.get("SUPABASE_URL")!,
  Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!,
);

async function sha256Hex(text: string): Promise<string> {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function distanceM(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const rad = Math.PI / 180;
  const dLat = (lat2 - lat1) * rad;
  const dLon = (lon2 - lon1) * rad;
  const a = Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.sqrt(a));
}

const SERIAL_RE = /^NX-[0-9A-F]{8}$/;

// Dates de compilation « Dec  4 2026 18:23:13 » : a plus recente que b ?
function newerBuild(a: unknown, b: unknown): boolean {
  if (typeof a !== "string" || typeof b !== "string") return false;
  const ta = Date.parse(a.replace(/\s+/g, " ")), tb = Date.parse(b.replace(/\s+/g, " "));
  return Number.isFinite(ta) && Number.isFinite(tb) && ta > tb;
}

// Reponse au boitier : du JSON, mais envoye comme des octets bruts. En JSON, le reseau
// de Supabase (Cloudflare) decoupe la reponse en morceaux (Transfer-Encoding: chunked)
// et le modem 4G ne garde que le premier : une reponse de plus de ~400 octets arrivait
// coupee, donc illisible (consignes, decodage et mise a jour ignores). En
// application/octet-stream, la reponse part d'un bloc avec sa taille (Content-Length).
function reply(obj: unknown): Response {
  return new Response(new TextEncoder().encode(JSON.stringify(obj)), {
    headers: { "content-type": "application/octet-stream" },
  });
}

const num = (v: unknown): number | null =>
  typeof v === "number" && Number.isFinite(v) ? v : null;

type CellLoc = { key: string; lat: number; lon: number; acc: number; fresh: boolean };

// Position approximative a partir de l'antenne 4G du boitier (quand le GPS ne
// capte pas). Base publique BeaconDB, sans cle. Resultat reutilise tant que
// l'antenne ne change pas : une seule requete externe par antenne.
async function cellLocation(dev: Record<string, any>, cell: unknown): Promise<CellLoc | null> {
  if (!cell || typeof cell !== "object") return null;
  const c = cell as Record<string, unknown>;
  const radio = typeof c.radio === "string" && ["lte", "wcdma", "gsm"].includes(c.radio) ? c.radio : null;
  const mcc = num(c.mcc), mnc = num(c.mnc), lac = num(c.lac), cid = num(c.cid);
  if (!radio || !mcc || mnc === null || lac === null || !cid) return null;
  const key = `${radio}:${mcc}:${mnc}:${lac}:${cid}`;
  if (dev.last_cell_key === key && dev.last_cell_lat !== null && dev.last_cell_lon !== null) {
    return { key, lat: dev.last_cell_lat, lon: dev.last_cell_lon, acc: dev.last_cell_acc ?? 0, fresh: false };
  }
  try {
    const r = await fetch("https://api.beacondb.net/v1/geolocate", {
      method: "POST",
      headers: { "content-type": "application/json", "user-agent": "seadoo-tracker/1.0" },
      body: JSON.stringify({
        considerIp: false,
        cellTowers: [{ radioType: radio, mobileCountryCode: mcc, mobileNetworkCode: mnc, locationAreaCode: lac, cellId: cid }],
      }),
      signal: AbortSignal.timeout(5000),
    });
    if (!r.ok) return null;
    const j = await r.json();
    const lat = num(j?.location?.lat), lon = num(j?.location?.lng);
    if (lat === null || lon === null) return null;
    return { key, lat, lon, acc: Math.round(num(j.accuracy) ?? 0), fresh: true };
  } catch {
    return null;   // base injoignable : on garde le point, sans position approximative
  }
}

Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("method not allowed", { status: 405 });

  let p: Record<string, unknown>;
  try {
    p = await req.json();
  } catch {
    return new Response("bad json", { status: 400 });
  }
  if (typeof p.device_id !== "string" || typeof p.key !== "string") {
    return new Response("missing device_id/key", { status: 400 });
  }

  let { data: dev } = await supabase.from("devices").select("*").eq("id", p.device_id)
    .maybeSingle();
  const serial = typeof p.serial === "string" && SERIAL_RE.test(p.serial) ? p.serial : null;
  const claimH = typeof p.claim_h === "string" && /^[0-9a-f]{64}$/.test(p.claim_h) ? p.claim_h : null;
  // Boitier neuf : il s'enregistre a son premier contact (identifiant = numero de serie).
  // Il reste sans proprietaire jusqu'a ce qu'un client le relie avec le code de l'etiquette.
  if (!dev && serial && claimH && p.device_id === serial && (p.key as string).length >= 32) {
    const { data: created, error } = await supabase.from("devices").insert({
      id: serial, serial, name: serial, key_hash: await sha256Hex(p.key), claim_hash: claimH,
    }).select("*").maybeSingle();
    if (error && error.code !== "23505") return new Response(error.message, { status: 500 });
    dev = created ?? (await supabase.from("devices").select("*").eq("id", serial).maybeSingle()).data;
  }
  const keyHash = await sha256Hex(p.key as string);
  // Boitier remis a zero a l'atelier (« tout effacer ») : nouvelle cle et nouveau code.
  // Accepte seulement s'il n'appartient a aucun compte (retire du compte avant).
  if (dev && dev.key_hash !== keyHash && serial && claimH && dev.id === serial && dev.serial === serial &&
      !dev.owner_id && (p.key as string).length >= 32) {
    await supabase.from("devices").update({ key_hash: keyHash, claim_hash: claimH, claim_failures: 0 })
      .eq("id", dev.id).is("owner_id", null);
    dev = { ...dev, key_hash: keyHash, claim_hash: claimH, claim_failures: 0 };
  }
  if (!dev || dev.key_hash !== keyHash) {
    // Numero connu mais encore relie a un compte : 409, pour que l'atelier l'explique.
    let owned = !!dev?.owner_id;
    if (!dev && serial) {
      const { data: other } = await supabase.from("devices").select("owner_id").eq("serial", serial).maybeSingle();
      owned = !!other?.owner_id;
    }
    return new Response(owned ? "owned" : "unauthorized", { status: owned ? 409 : 401 });
  }
  // Boitier deja en service avant les numeros de serie : on note son numero et son code.
  if ((!dev.serial && serial) || (!dev.claim_hash && claimH)) {
    const fix: Record<string, unknown> = {};
    if (!dev.serial && serial) fix.serial = serial;
    if (!dev.claim_hash && claimH) fix.claim_hash = claimH;
    await supabase.from("devices").update(fix).eq("id", dev.id);
  }

  // Regime en direct : paquet de releves pris chaque seconde moteur tournant (envoye
  // toutes les ~5 s). Le panel le recoit (Realtime) et le rejoue seconde par seconde.
  const live = p.live as Record<string, unknown> | undefined;
  // Positions chaque seconde : [age ms, lat, lon, km/h, tr/min], de la plus ancienne a la plus recente.
  const nowMs = Date.now();
  const gps = live && Array.isArray(live.gps)
    ? (live.gps as unknown[]).slice(-120).map((g) => Array.isArray(g)
      ? { age: num(g[0]), lat: num(g[1]), lon: num(g[2]), kmh: num(g[3]), rpm: num(g[4]) } : null)
      .filter((g): g is { age: number; lat: number; lon: number; kmh: number | null; rpm: number | null } =>
        !!g && g.age !== null && g.age >= 0 && g.age < 600000 && g.lat !== null && g.lon !== null &&
        Math.abs(g.lat) <= 90 && Math.abs(g.lon) <= 180 && !(g.lat === 0 && g.lon === 0))
    : [];
  if (gps.length) {
    await supabase.from("positions").insert(gps.map((g) => ({
      device_id: dev.id, ts: new Date(nowMs - g.age).toISOString(), lat: g.lat, lon: g.lon, kmh: g.kmh, rpm: g.rpm,
    })));
    const lastPt = gps[gps.length - 1];
    await supabase.from("devices").update({ last_lat: lastPt.lat, last_lon: lastPt.lon }).eq("id", dev.id);
    // Positions plus vieilles que 60 jours : les balades gardent leur propre trace.
    if (Math.random() < 0.01) {
      await supabase.from("positions").delete().lt("ts", new Date(nowMs - 60 * 86400000).toISOString());
    }
  }
  const hasRpm = live && typeof live === "object" && Array.isArray(live.rpm) && live.rpm.length > 0;
  if (live && typeof live === "object" && (hasRpm || gps.length)) {
    const clean = (a: unknown) => Array.isArray(a) ? a.slice(-60).map((v) => num(v)) : null;
    await supabase.from("live_batches").insert({
      device_id: dev.id,
      dt_ms: num(live.dt) ?? 1000,
      age_ms: Math.max(0, num(live.age) ?? 0),
      rpm: hasRpm ? clean(live.rpm) : null,
      speed: hasRpm ? clean(live.spd) : null,
      gps: gps.length ? gps.map((g) => [g.lat, g.lon, g.kmh, g.age]) : null,
    });
    // Table tampon : 10 dernieres minutes seulement (purge de temps en temps).
    if (Math.random() < 0.1) {
      await supabase.from("live_batches").delete().lt("ts", new Date(Date.now() - 600000).toISOString());
    }
  }
  // Voyants : ecarts a l'etat normal du bus signales par le boitier
  // [age ms, identifiant, octet, valeur, bits ecartes, 1 = apparition / 0 = retour normal].
  await handleCanEvents(dev, p, nowMs);

  // Envoi « direct seul » : pas de point d'historique, juste le contact et les consignes.
  if (p.live_only === true) {
    await supabase.from("devices").update({ last_seen: new Date().toISOString(), last_can_alive: true })
      .eq("id", dev.id);
    return reply(await commands(dev, p.sig_ver, p.fw, p.zones_v));
  }

  // Mise a jour a distance : le boitier demande un morceau du firmware cible.
  // Reponse brute (octets), lue par le modem avec +HTTPREAD.
  const oc = p.ota_chunk as Record<string, unknown> | undefined;
  if (oc && typeof oc === "object") {
    const off = num(oc.off), len = num(oc.len);
    if (!dev.fw_target || !dev.fw_path || oc.v !== dev.fw_target || off === null || len === null ||
        off < 0 || len < 1 || len > 65536 || off >= (dev.fw_size ?? 0)) {
      return new Response("no such chunk", { status: 404 });
    }
    const end = Math.min(off + len, dev.fw_size) - 1;
    const r = await fetch(`${Deno.env.get("SUPABASE_URL")}/storage/v1/object/firmware/${dev.fw_path}`, {
      headers: {
        authorization: `Bearer ${Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")}`,
        range: `bytes=${off}-${end}`,
      },
    });
    if (!r.ok) return new Response("storage " + r.status, { status: 502 });
    const bytes = new Uint8Array(await r.arrayBuffer());
    if (bytes.length !== end - off + 1) return new Response("short read", { status: 502 });
    await supabase.from("devices").update({ fw_progress: end + 1, last_seen: new Date().toISOString() })
      .eq("id", dev.id);
    return new Response(bytes, { headers: { "content-type": "application/octet-stream" } });
  }

  // Assistant de decodage : resume d'une etape terminee (pas un point de suivi).
  const cr = p.capture_result as Record<string, unknown> | undefined;
  if (cr && typeof cr === "object" && typeof cr.step === "string") {
    const { data: done } = await supabase.from("decode_steps").update({
      state: "done",
      ended_at: new Date().toISOString(),
      frames: num(cr.frames),
      summary: {
        dur_ms: num(cr.dur_ms), frames: num(cr.frames), overflow: num(cr.overflow),
        ids: Array.isArray(cr.ids) ? cr.ids : [],
        // Balade libre : serie temporelle (vitesse GPS + octets qui bougent), un point par seconde.
        series: cr.series && typeof cr.series === "object" ? cr.series : null,
      },
    }).eq("id", cr.step).eq("device_id", dev.id).select("step_key").maybeSingle();
    // Sortie en mer lancee d'un clic : le boitier repasse seul en suivi (antivol, balades).
    if (done?.step_key === "sea") {
      await supabase.from("devices").update({ mode: "tracker" }).eq("id", dev.id);
      dev.mode = "tracker";
    }
    return reply(await commands(dev));
  }

  const lat = num(p.lat), lon = num(p.lon);
  const fix = p.fix === true && lat !== null && lon !== null;
  // Mode dans lequel le boitier tourne (absent sur les anciens firmwares = suivi).
  const mode = p.mode === "sniffer" ? "sniffer" : "tracker";
  const cellLoc = fix ? null : await cellLocation(dev, p.cell);

  const { error } = await supabase.from("telemetry").insert({
    device_id: dev.id,
    fix,
    lat: fix ? lat : null,
    lon: fix ? lon : null,
    gps_speed_kmh: num(p.gps_speed_kmh),
    hdop: num(p.hdop),
    can_alive: p.can_alive === true,
    rpm: num(p.rpm),
    speed_kmh: num(p.speed_kmh),
    fuel_pct: num(p.fuel_pct),
    engine_hours: num(p.engine_hours),
    coolant_c: num(p.coolant_c),
    batt_v: num(p.batt_v),
    rssi: num(p.rssi),
    mode: mode,
    can_frames: num(p.can_frames),
    gps_sats: num(p.gps_sats),
    gps_sats_view: num(p.gps_sats_view),
    operator: typeof p.operator === "string" ? p.operator.slice(0, 64) : null,
    can_errors: num(p.can_errors),
    can_missed: num(p.can_missed),
    uptime_s: num(p.uptime_s),
    box_batt_v: num(p.box_batt_v),
    reset_reason: typeof p.reset_reason === "string" ? p.reset_reason.slice(0, 40) : null,
    cell_lat: cellLoc?.lat ?? null,
    cell_lon: cellLoc?.lon ?? null,
    cell_acc: cellLoc?.acc ?? null,
  });
  if (error) return new Response(error.message, { status: 500 });

  // Accu du boitier : alerte au passage sous 3,45 V, fin d'alerte au-dessus de 3,7 V.
  const boxV = num(p.box_batt_v);
  let boxLow = dev.box_batt_low === true;
  if (boxV !== null && boxV > 1) {               // < 1 V : mesure absente (accu retire)
    if (!boxLow && boxV < 3.45) {
      boxLow = true;
      await supabase.from("alerts").insert({ device_id: dev.id, kind: "box_battery_low",
        message: `Accu du boîtier ${dev.name} faible (${boxV.toFixed(2)} V) : à recharger ou remplacer` });
    } else if (boxLow && boxV > 3.7) {
      boxLow = false;
      await supabase.from("alerts").insert({ device_id: dev.id, kind: "box_battery_ok",
        message: `Accu du boîtier ${dev.name} rechargé (${boxV.toFixed(2)} V)` });
    }
  }
  if (p.reset_reason === "chute de tension") {
    // Une seule alerte par redemarrage : le boitier envoie la raison pendant 10 min.
    const since = new Date(Date.now() - 15 * 60 * 1000).toISOString();
    const { count } = await supabase.from("alerts").select("id", { count: "exact", head: true })
      .eq("device_id", dev.id).eq("kind", "brownout").gte("ts", since);
    if (!count) {
      await supabase.from("alerts").insert({ device_id: dev.id, kind: "brownout",
        message: `${dev.name} a redémarré après une chute de tension : vérifier l'accu du boîtier` });
    }
  }

  // Cloture virtuelle : alerte au franchissement uniquement (pas a chaque point).
  let outside = dev.outside_geofence as boolean;
  if (fix && dev.geofence_lat !== null && dev.geofence_lon !== null && dev.geofence_radius_m) {
    const d = distanceM(lat!, lon!, dev.geofence_lat, dev.geofence_lon);
    const nowOutside = d > dev.geofence_radius_m;
    if (nowOutside !== outside) {
      await supabase.from("alerts").insert({
        device_id: dev.id,
        kind: nowOutside ? "geofence_exit" : "geofence_enter",
        message: nowOutside
          ? `${dev.name} est sorti de la zone (${Math.round(d)} m du centre)`
          : `${dev.name} est revenu dans la zone`,
      });
      outside = nowOutside;
    }
  }

  const update: Record<string, unknown> = {
    last_seen: new Date().toISOString(),
    last_can_alive: p.can_alive === true,
    current_mode: mode,
    outside_geofence: outside,
  };
  // Le sniffer ne rapporte pas l'etat du relais : on ne l'ecrase pas.
  if (typeof p.inhibit_active === "boolean") update.inhibit_active = p.inhibit_active;
  update.box_batt_low = boxLow;
  if (cellLoc) {
    update.last_cell_key = cellLoc.key;
    update.last_cell_lat = cellLoc.lat;
    update.last_cell_lon = cellLoc.lon;
    update.last_cell_acc = cellLoc.acc;
    update.last_cell_at = update.last_seen;
  }
  if (fix) {
    update.last_lat = lat;
    update.last_lon = lon;
  }
  if (typeof p.sig_ver === "number") update.signals_applied_ver = p.sig_ver;
  // Version du firmware qui tourne ; mise a jour terminee quand elle atteint la cible.
  if (typeof p.fw === "string" && /^[0-9a-f]{16}$/.test(p.fw)) {
    update.fw_version = p.fw;
    if (typeof p.fw_built === "string") update.fw_built = p.fw_built.slice(0, 32);
    if (p.fw === dev.fw_target) { update.fw_error = null; update.fw_progress = null; }
    // Le boitier tourne deja sur une version plus recente que la cible (installee en USB) :
    // la mise a jour en attente est abandonnee, pour ne jamais revenir en arriere.
    else if (dev.fw_target && newerBuild(p.fw_built, dev.fw_target_built)) {
      update.fw_target = p.fw;
      update.fw_target_built = p.fw_built;
      update.fw_progress = null;
      dev.fw_target = p.fw;
    }
  }
  if (typeof p.ota_error === "string") {
    update.fw_error = p.ota_error.slice(0, 120);
    update.fw_progress = null;
  }
  await supabase.from("devices").update(update).eq("id", dev.id);

  // Progression de l'etape en cours (nombre de trames vues jusqu'ici).
  const cap = p.capture as Record<string, unknown> | undefined;
  if (cap && typeof cap.step === "string" && num(cap.frames) !== null) {
    await supabase.from("decode_steps").update({ frames: num(cap.frames) })
      .eq("id", cap.step).eq("device_id", dev.id).in("state", ["recording", "stopping"]);
  }

  return reply(await commands(dev, p.sig_ver, p.fw, p.zones_v));
});

// Consignes renvoyees au boitier a chaque contact.
// Zones interdites du compte, telles que le boitier les garde en memoire (memes limites
// que lui : 16 zones, 400 points). Version = empreinte du contenu.
async function zonesForBox(ownerId: string | null) {
  let list: { id: number; l: number; p: number[][] }[] = [];
  if (ownerId) {
    const { data } = await supabase.from("zones").select("id,points,limit_kmh")
      .eq("owner_id", ownerId).eq("kind", "forbidden").order("id");
    let pts = 0;
    for (const z of data ?? []) {
      const p = (z.points as number[][]).map(([la, lo]) => [Math.round(la * 1e5) / 1e5, Math.round(lo * 1e5) / 1e5]);
      if (list.length >= 16 || pts + p.length > 400) continue;
      pts += p.length;
      list.push({ id: z.id, l: z.limit_kmh ?? 0, p });
    }
  }
  return { v: (await sha256Hex(JSON.stringify(list))).slice(0, 12), list };
}

async function handleCanEvents(dev: Record<string, any>, p: Record<string, unknown>, nowMs: number) {
  const patch: Record<string, unknown> = {};
  const pct = num(p.watch_pct);
  if (pct !== null && pct !== dev.watch_pct) patch.watch_pct = pct;
  let active: string[] = Array.isArray(dev.flags_active) ? [...dev.flags_active] : [];
  // Moteur arrete (point complet) : plus aucun voyant allume.
  if (p.live_only !== true && p.can_alive === false && active.length) active = [];
  const evs = Array.isArray(p.can_ev) ? (p.can_ev as unknown[]).slice(-64) : [];
  if (evs.length) {
    const { data: flags } = await supabase.from("can_flags").select("id,vehicle_model_id,can_id,byte,mask,name,notify");
    const known = (flags ?? []).filter((f) => !f.vehicle_model_id || f.vehicle_model_id === dev.vehicle_model_id);
    const rows: Record<string, unknown>[] = [];
    for (const e of evs) {
      if (!Array.isArray(e) || e.length < 6) continue;
      const [age, id, byte, val, bits, on] = e.map((v) => num(v));
      if (age === null || id === null || byte === null || val === null || bits === null || on === null) continue;
      const ts = new Date(nowMs - Math.max(0, Math.min(age, 600000))).toISOString();
      const f = known.find((k) => k.can_id === id && k.byte === byte && (!k.mask || (k.mask & bits)));
      rows.push({ device_id: dev.id, ts, can_id: id, byte, val, dev: bits, is_on: on === 1, flag_id: f?.id ?? null });
      if (!f) continue;
      if (on === 1 && !active.includes(f.name)) {
        active.push(f.name);
        if (f.notify) {
          await supabase.from("alerts").insert({ device_id: dev.id, ts, kind: "engine_flag",
            message: `Voyant « ${f.name} » allumé sur ${dev.name}` });
        }
      } else if (on === 0) {
        active = active.filter((n) => n !== f.name);
      }
    }
    if (rows.length) await supabase.from("can_events").insert(rows);
  }
  if (JSON.stringify(active) !== JSON.stringify(dev.flags_active ?? [])) patch.flags_active = active;
  if (Object.keys(patch).length) await supabase.from("devices").update(patch).eq("id", dev.id);
}

async function commands(dev: Record<string, any>, sigVer?: unknown, fw?: unknown, zonesV?: unknown) {
  const out: Record<string, unknown> = {
    start_inhibit: dev.start_inhibit,
    speed_limit: dev.speed_limit,
    active_interval_s: dev.active_interval_s,
    parked_interval_s: dev.parked_interval_s,
    collision_radius_m: dev.collision_radius_m,
    // Mode a l'arret (power_save reste envoye pour les anciens logiciels : hibernation).
    sleep_mode: dev.sleep_mode ?? (dev.power_save ? "deep" : "connected"),
    power_save: (dev.sleep_mode ?? (dev.power_save ? "deep" : "connected")) === "deep",
    mode: dev.mode ?? "tracker",
    // Voyants : changer d'epoque = le boitier reapprend l'etat normal du bus.
    watch_ep: dev.watch_epoch ?? 1,
  };
  // Decodage CAN choisi dans le tableau de bord : envoye tant que le boitier n'a
  // pas confirme cette version.
  if (dev.signals && dev.signals_ver > 0 && sigVer !== dev.signals_ver) {
    out.signals = dev.signals;
    out.sig_ver = dev.signals_ver;
  }
  // Zones interdites : envoyees quand le boitier n'a pas la derniere version (il les
  // garde et se situe seul, meme sans 4G). Seulement aux logiciels qui savent les garder.
  if (typeof zonesV === "string") {
    const zs = await zonesForBox(dev.owner_id ?? null);
    if (zs.v !== zonesV) out.zones = zs;
  }
  // Mise a jour a distance : seulement pour un firmware qui sait la faire (il rapporte fw).
  if (dev.fw_target && dev.fw_path && dev.fw_size && dev.fw_sum && typeof fw === "string" &&
      fw !== dev.fw_target) {
    out.ota = { v: dev.fw_target, size: dev.fw_size, sum: dev.fw_sum };
  }
  // Consigne de capture : envoyee tant qu'une etape est en cours, meme si l'assistant
  // a ete ferme sur le telephone (sortie en mer : le telephone reste dans la poche).
  // Assistant ouvert : contact toutes les 5 s ; ferme pendant une etape : toutes les 15 s.
  const { data: step } = await supabase.from("decode_steps").select("id,state,step_key")
    .eq("device_id", dev.id).in("state", ["recording", "stopping"])
    .order("started_at", { ascending: false }).limit(1).maybeSingle();
  if (dev.decode_active || step) {
    out.poll_s = dev.decode_active ? 5 : 15;
    out.capture = step
      ? { step: step.id, rec: step.state === "recording", series: step.step_key === "ride" || step.step_key === "sea" }
      : { step: "", rec: false };
  } else {
    out.poll_s = 60;
  }
  return out;
}
