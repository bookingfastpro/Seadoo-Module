// Profil universel : tous les boîtiers du commerce
//
// Aucun decodage en dur : le decodage du vehicule choisi par le client dans l'app
// (catalogue) est envoye au boitier par le serveur et garde en memoire.
// Les cases ci-dessous fixent seulement les valeurs que le boitier sait recevoir.
#pragma once
#include "profile_types.h"

#define PROFILE_NAME "universel"

static const CanSignal CAN_SIGNALS[] = {
  // name           id     start len  BE     scale  offset
  {"rpm",           0x000, 0,    2,   true,  1.0f,  0.0f},
  {"speed_kmh",     0x000, 0,    2,   true,  1.0f,  0.0f},
  {"fuel_pct",      0x000, 0,    1,   true,  1.0f,  0.0f},
  {"engine_hours",  0x000, 0,    2,   true,  1.0f,  0.0f},
  {"coolant_c",     0x000, 0,    1,   true,  1.0f,  0.0f},
  {"batt_v",        0x000, 0,    1,   true,  1.0f,  0.0f},
};
static const size_t CAN_SIGNAL_COUNT = sizeof(CAN_SIGNALS) / sizeof(CAN_SIGNALS[0]);

static const DiagFrame DIAG_LIMIT_ON[] = {
};
static const size_t DIAG_LIMIT_ON_COUNT = sizeof(DIAG_LIMIT_ON) / sizeof(DIAG_LIMIT_ON[0]);

static const DiagFrame DIAG_LIMIT_OFF[] = {
};
static const size_t DIAG_LIMIT_OFF_COUNT = sizeof(DIAG_LIMIT_OFF) / sizeof(DIAG_LIMIT_OFF[0]);
