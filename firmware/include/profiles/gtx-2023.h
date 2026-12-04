// Profil véhicule : Sea-Doo GTX 2023
//
// À remplir après la séance de décodage (docs/02) et la capture de bridage (docs/08).
// Les identifiants/octets peuvent différer du GTX 2026 : chaque modèle a son fichier.
#pragma once
#include "profile_types.h"

#define PROFILE_NAME "Sea-Doo GTX 2023"

// --- Signaux CAN à lire (id = 0 => ignoré tant que non décodé) ---
static const CanSignal CAN_SIGNALS[] = {
  // name           id     start len  BE     scale  offset
  // Releve le 2026-12-04 avec l'assistant : ralenti 2011 tr/min decode pour 2000 lus.
  {"rpm",           0x102, 0,    2,   true,  0.25f, 0.0f},
  {"speed_kmh",     0x000, 0,    2,   true,  1.0f,  0.0f},
  {"fuel_pct",      0x000, 0,    1,   true,  1.0f,  0.0f},
  // Releve le 2026-12-04 : compteur en minutes (40140 = 669,0 h, conforme au compteur).
  {"engine_hours",  0x342, 6,    2,   true,  1.0f / 60.0f, 0.0f},
  {"coolant_c",     0x000, 0,    1,   true,  1.0f,  0.0f},
  // Releve le 2026-12-04 : 12,3 V contact mis, 14,05 V au ralenti (charge), 12,35 V apres.
  {"batt_v",        0x342, 4,    1,   true,  0.1f,  0.0f},
};
static const size_t CAN_SIGNAL_COUNT = sizeof(CAN_SIGNALS) / sizeof(CAN_SIGNALS[0]);

// --- Commande de bridage (capturée sur l'OtoTrak). Vide = n'émet rien. ---
static const DiagFrame DIAG_LIMIT_ON[] = {
  // {0x7E0, 8, {0x02, 0x10, 0x03, 0, 0, 0, 0, 0}, 60},   // exemple de FORME, à remplacer
};
static const size_t DIAG_LIMIT_ON_COUNT = sizeof(DIAG_LIMIT_ON) / sizeof(DIAG_LIMIT_ON[0]);

static const DiagFrame DIAG_LIMIT_OFF[] = {
};
static const size_t DIAG_LIMIT_OFF_COUNT = sizeof(DIAG_LIMIT_OFF) / sizeof(DIAG_LIMIT_OFF[0]);
