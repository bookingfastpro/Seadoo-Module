// Boitier de suivi Sea-Doo perso
// Carte : LilyGO T-SIM7600G-H (ESP32 + modem LTE SIM7600 + GNSS) + transceiver CAN 3,3 V
//
// Principe :
//  - ecoute le bus CAN du jet-ski en LECTURE SEULE (le boitier n'emet jamais sur le bus)
//  - releve la position GNSS
//  - envoie le tout en HTTPS a votre serveur (fonction Supabase "ingest")
//  - la reponse du serveur contient les consignes (anti-demarrage, rythme d'envoi)
//  - jet-ski eteint : sommeil profond, reveil periodique pour donner la position

#define TINY_GSM_MODEM_SIM7600
#define TINY_GSM_RX_BUFFER 1024

#include <Arduino.h>
#include <ArduinoJson.h>
#include <Preferences.h>
#include <SD.h>
#include <SPI.h>
#include <TinyGsmClient.h>
#include "driver/gpio.h"
#include "driver/rtc_io.h"
#include "driver/twai.h"
#include "esp_sleep.h"
#include "esp_ota_ops.h"
#include "mbedtls/sha256.h"
#include <Update.h>

#include "config.h"
#include "profile_types.h"
#include VEHICLE_PROFILE        // décodage CAN + bridage du modèle de CE boîtier
#include "collision.h"
#include "throttle.h"

// Identite du boitier, en memoire (NVS) : le meme logiciel sert a tous les boitiers.
// Numero de serie tire de la puce, cle et code d'appairage tires au sort au premier
// demarrage (voir loadIdentity). Un ancien config.h avec DEVICE_ID/DEVICE_KEY sert
// seulement a reprendre l'identite d'un boitier deja en service.
static String devId, devKey, devSerial, claimCode, claimHash;
#ifndef MODEM_DTR_PIN
#define MODEM_DTR_PIN 32      // LilyGO T-SIM7600 : DTR du modem (veille connectee)
#endif
#ifndef WAKE_ON_CAN_RX
#define WAKE_ON_CAN_RX 1      // veille legere reveillee par la ligne CAN (moteur), sans fil en plus
#endif
#ifndef NAUTIX_PRODUCTION
#define NAUTIX_PRODUCTION 0   // 1 = logiciel des boitiers neufs (env production) : jamais d'identite en dur
#endif
static const char FW_MARK[] = "NAUTIX-FW:t-sim7600";   // reconnu par le panel avant une mise a jour
// Date de compilation, lue par le panel dans le fichier : il previent avant d'installer
// une version plus ancienne que celle du boitier.
static const char FW_BUILD[] = "NAUTIX-BUILD:" __DATE__ " " __TIME__;

#ifndef SNIFFER_WEB
#define SNIFFER_WEB 1          // page web locale en mode sniffer (voir sniffer_web.h)
#endif
#if SNIFFER_WEB
#include "sniffer_web.h"
#endif
#ifndef SNIFFER_SERIAL_FRAMES
#define SNIFFER_SERIAL_FRAMES 0  // 1 = recopier chaque trame sur le port serie (bus lent seulement)
#endif
#ifndef SNIFFER_HEARTBEAT_S
#define SNIFFER_HEARTBEAT_S 60  // mode sniffer : signe de vie au serveur (et lecture du mode voulu)
#endif
#ifndef CAN_SELFTEST
#define CAN_SELFTEST 0
#endif
#if CAN_SELFTEST && !SNIFFER_MODE
#error "CAN_SELFTEST ne s'utilise qu'en mode sniffer (SNIFFER_MODE 1)"
#endif

#if COLLISION_ENABLE
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#endif

#define SerialAT Serial1

TinyGsm modem(SerialAT);
Preferences prefs;

#if TRANSPORT_MQTT
#include <PubSubClient.h>
#if MQTT_USE_TLS
// TinyGSM ne gere pas le TLS du SIM7600 : le chiffrement est fait par l'ESP32
// (mbedTLS, bibliotheque SSLClient) par-dessus une liaison TCP du modem.
#include <SSLClient.h>
TinyGsmClient gsmTcp(modem);
SSLClient netClient(&gsmTcp);
#else
TinyGsmClient netClient(modem);
#endif
PubSubClient mqtt(netClient);
static char telTopic[48], cmdTopic[48];
#endif

// ---------- Etat ----------
static float signalValue[CAN_SIGNAL_COUNT];
static uint32_t signalSeenMs[CAN_SIGNAL_COUNT];   // 0 = jamais recu
static uint32_t lastCanMs = 0;                    // 0 = aucune trame depuis le reveil
static uint32_t canFrameCount = 0;
static uint32_t lastReportMs = 0;
static bool reportedOnce = false;
// Demarrage ou reveil sans fix GPS : le premier point part tout de suite (le panel
// s'actualise des que la 4G est la), puis le boitier attend le GPS pour envoyer la position.
static bool lastFixOk = false, fixPending = false;
static uint32_t fixWaitStart = 0;
static bool modemReady = false;
static bool inhibitWanted = false;                // consigne du serveur
static bool inhibitActive = false;                // etat reel du relais
static uint32_t activeIntervalS = ACTIVE_INTERVAL_S;
static uint32_t parkedIntervalS = PARKED_INTERVAL_S;
// Mode a l'arret, choisi dans le panel (garde en memoire) :
//   SLEEP_CONNECTED : Reactif     - 4G en veille connectee, demarrage vu en ~5 s
//   SLEEP_WATCH     : Stockage    - 4G eteinte, ecoute du bus : demarrage vu en ~40-60 s
//   SLEEP_DEEP      : Hibernation - 4G eteinte, sommeil profond (reveil minuterie seul)
enum { SLEEP_CONNECTED = 0, SLEEP_WATCH = 1, SLEEP_DEEP = 2 };
static uint8_t sleepMode = SLEEP_CONNECTED;
static const char *sleepModeName(uint8_t m) { return m == SLEEP_WATCH ? "stockage" : m == SLEEP_DEEP ? "hibernation" : "reactif"; }
// Mode courant, choisi a chaud depuis le tableau de bord et garde en memoire (NVS).
// SNIFFER_MODE (config.h) ne sert plus que de valeur par defaut au premier demarrage.
static bool snifferMode = SNIFFER_MODE;
// Le SIM7600 donne la vitesse GPS en noeuds (TinyGSM : "Speed Over Ground. Unit is knots").
static constexpr float KNOTS_TO_KMH = 1.852f;

// ---------- Diagnostic d'alimentation (carte LilyGO T-SIM7600) ----------
// La carte mesure son accu 18650 derriere un pont diviseur par 2.
// Sur la carte v1.3, l'accu est mesure sur IO35 (schema LilyGO T54_V1.3). L'entree
// solaire n'est pas mesuree : sa broche n'est pas la meme selon les versions.
#define BOARD_BAT_ADC   35
static float boardVolts(int pin) {
  uint32_t mv = 0;
  for (int i = 0; i < 8; i++) mv += analogReadMilliVolts(pin);
  return (mv / 8) * 2 / 1000.0f;
}
// Etat garde a travers un redemarrage logiciel (veille legere) et le sommeil profond.
// Valide seulement si magic est bon (sinon : premiere mise sous tension, memoire au hasard).
#define WAKE_MAGIC 0x4E585731UL
struct WakeState { uint32_t magic; uint8_t lightWake; bool engineWakeOff; };
RTC_NOINIT_ATTR static WakeState wakeState;
enum { LIGHT_NONE = 0, LIGHT_ENGINE = 1, LIGHT_TIMER = 2 };
static uint8_t bootLightWake = LIGHT_NONE;   // lu au demarrage, ou au reveil de veille legere
static uint32_t wakeMs = 0;                  // dernier demarrage ou reveil (millis)
static bool inPlaceWake = false;             // reveil de veille legere sans redemarrage
// Economie d'accu : reveils de la minuterie sans fix GPS d'affilee (jet-ski a l'abri).
RTC_DATA_ATTR static uint8_t gpsMissStreak = 0;
static uint32_t fixWaitMaxMs = 0;            // duree d'attente du GPS pour ce reveil
static bool fixWaitTimer = false;            // attente lancee par un reveil de la minuterie

static void wakeStateInit() {
  if (wakeState.magic != WAKE_MAGIC) wakeState = {WAKE_MAGIC, LIGHT_NONE, false};
  bootLightWake = esp_reset_reason() == ESP_RST_SW ? wakeState.lightWake : LIGHT_NONE;
  wakeState.lightWake = LIGHT_NONE;
}

// Reveil declenche par le bus CAN (moteur) : sommeil profond (broche de reveil) ou veille legere.
static bool wokeByEngine() {
  if (inPlaceWake) return bootLightWake == LIGHT_ENGINE;
  if (esp_reset_reason() == ESP_RST_DEEPSLEEP) return esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_EXT1;
  return bootLightWake == LIGHT_ENGINE;
}

static const char *resetReasonText() {
  if (inPlaceWake) return bootLightWake == LIGHT_ENGINE ? "reveil (moteur)" : "reveil (minuterie)";
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON:   return "mise sous tension";
    case ESP_RST_BROWNOUT:  return "chute de tension";
    case ESP_RST_DEEPSLEEP:
      return esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_EXT1 ? "reveil (moteur)" : "reveil (minuterie)";
    case ESP_RST_SW:
      return bootLightWake == LIGHT_ENGINE ? "reveil (moteur)" : bootLightWake == LIGHT_TIMER ? "reveil (minuterie)"
                                                                                               : "redemarrage logiciel";
    case ESP_RST_PANIC:     return "plantage";
    case ESP_RST_INT_WDT: case ESP_RST_TASK_WDT: case ESP_RST_WDT: return "chien de garde";
    case ESP_RST_EXT:       return "bouton reset";
    default:                return "inconnue";
  }
}
static int gpsSatsUsed = -1, gpsSatsView = -1;      // derniere lecture GNSS (-1 = inconnu)

// ---------- CAN ----------
static bool canStart() {
  // Ecoute seule par defaut (ne peut rien perturber). Mode normal uniquement si
  // le bridage par diagnostic est actif, car il faut alors emettre vers l'ECM.
#if CAN_SELFTEST
  // Test sans jet-ski : le boitier s'envoie ses propres trames (pas d'acquittement
  // necessaire). Il EMET : a ne jamais utiliser branche sur le jet-ski.
  twai_mode_t canMode = TWAI_MODE_NO_ACK;
#elif DIAG_LIMIT_ENABLE
  twai_mode_t canMode = TWAI_MODE_NORMAL;
#else
  twai_mode_t canMode = TWAI_MODE_LISTEN_ONLY;
#endif
  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT((gpio_num_t)CAN_TX_PIN, (gpio_num_t)CAN_RX_PIN,
                                                        canMode);
  g.rx_queue_len = 512;   // marge pour ne rien perdre pendant une ecriture SD ou une requete web
#if CAN_BITRATE_KBPS == 250
  twai_timing_config_t t = TWAI_TIMING_CONFIG_250KBITS();
#elif CAN_BITRATE_KBPS == 1000
  twai_timing_config_t t = TWAI_TIMING_CONFIG_1MBITS();
#else
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
#endif
  twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();
  if (twai_driver_install(&g, &t, &f) != ESP_OK) return false;
  return twai_start() == ESP_OK;
}

// ---------- Signaux CAN : profil compile, remplacable a distance ----------
// Au demarrage : profil du modele (profiles/*.h). Le tableau de bord (assistant de
// decodage) peut envoyer un nouveau decodage : il est applique sans reflasher et
// garde en memoire (NVS). sigVer = version appliquee, renvoyee au serveur.
static CanSignal sigs[CAN_SIGNAL_COUNT];
static int32_t sigVer = 0;
static portMUX_TYPE sigMux = portMUX_INITIALIZER_UNLOCKED;

// JSON : [{"n":"rpm","id":258,"s":2,"l":2,"be":true,"k":0.25,"o":0}, ...]
// Un signal absent garde la valeur du profil compile ; id 0 = desactive.
static bool applySignalsJson(const String &json, bool save) {
  JsonDocument d;
  if (deserializeJson(d, json) || !d.is<JsonArray>()) return false;
  CanSignal next[CAN_SIGNAL_COUNT];
  for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++) next[i] = CAN_SIGNALS[i];
  for (JsonObject o : d.as<JsonArray>()) {
    const char *n = o["n"] | "";
    for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++) {
      if (strcmp(n, CAN_SIGNALS[i].name) != 0) continue;
      uint8_t s = o["s"] | 0, l = o["l"] | 1;
      if (s > 7 || (l != 1 && l != 2) || s + l > 8) break;
      next[i].id = o["id"] | 0;
      next[i].startByte = s;
      next[i].lenBytes = l;
      next[i].bigEndian = o["be"] | true;
      next[i].scale = o["k"] | 1.0f;
      next[i].offset = o["o"] | 0.0f;
    }
  }
  portENTER_CRITICAL(&sigMux);
  for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++) sigs[i] = next[i];
  portEXIT_CRITICAL(&sigMux);
  if (save) prefs.putString("signals", json);
  return true;
}

static void loadSignals() {
  for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++) sigs[i] = CAN_SIGNALS[i];
  sigVer = prefs.getInt("sig_ver", 0);
  String saved = prefs.getString("signals", "");
  if (saved.length() && applySignalsJson(saved, false))
    Serial.printf("Decodage CAN : version %ld (recu du tableau de bord)\n", (long)sigVer);
}

// Reponse serveur : {"signals":[...],"sig_ver":N} quand un nouveau decodage existe.
static void applySignalsFromServer(JsonDocument &r) {
  if (!r["signals"].is<JsonArray>()) return;
  int32_t v = r["sig_ver"] | 0;
  if (v == sigVer) return;
  String json;
  serializeJson(r["signals"], json);
  if (!applySignalsJson(json, true)) return;
  sigVer = v;
  prefs.putInt("sig_ver", v);
  Serial.printf("# Nouveau decodage CAN applique (version %ld)\n", (long)v);
}

// ---------- Capture par etape (assistant de decodage, mode sniffer) ----------
// Pendant une etape (ex. "ralenti"), on resume chaque identifiant CAN : nombre de
// trames, min / max / moyenne de chaque octet, moyenne des valeurs 16 bits
// (gros- et petit-boutiste). Quelques Ko au lieu de plusieurs Mo de trames brutes.
#define CAP_MAX_IDS 96
struct CapId {
  uint32_t id, n;
  uint8_t dlc, mn[8], mx[8];
  uint32_t sum[8];
  uint64_t sbe[7], sle[7];
};
static CapId capIds[CAP_MAX_IDS];
static volatile int capCount = 0;
static volatile bool capRecording = false;
static volatile uint32_t capFrames = 0, capOverflow = 0, capStartMs = 0;
static portMUX_TYPE capMux = portMUX_INITIALIZER_UNLOCKED;

static void capReset() {
  portENTER_CRITICAL(&capMux);
  capCount = 0;
  capFrames = 0;
  capOverflow = 0;
  capStartMs = millis();
  portEXIT_CRITICAL(&capMux);
}

static void capAdd(const twai_message_t &m) {
  portENTER_CRITICAL(&capMux);
  CapId *c = nullptr;
  for (int i = 0; i < capCount; i++)
    if (capIds[i].id == m.identifier) { c = &capIds[i]; break; }
  if (!c && capCount < CAP_MAX_IDS) {
    c = &capIds[capCount++];
    memset(c, 0, sizeof(*c));
    c->id = m.identifier;
    memset(c->mn, 0xFF, 8);
  }
  if (c) {
    uint8_t dlc = m.data_length_code > 8 ? 8 : m.data_length_code;
    if (dlc > c->dlc) c->dlc = dlc;
    c->n++;
    for (int b = 0; b < dlc; b++) {
      uint8_t v = m.data[b];
      if (v < c->mn[b]) c->mn[b] = v;
      if (v > c->mx[b]) c->mx[b] = v;
      c->sum[b] += v;
      if (b < dlc - 1) {
        c->sbe[b] += ((uint32_t)v << 8) | m.data[b + 1];
        c->sle[b] += ((uint32_t)m.data[b + 1] << 8) | v;
      }
    }
    capFrames++;
  } else {
    capOverflow++;
  }
  portEXIT_CRITICAL(&capMux);
}

// ---------- Balade libre : serie temporelle (un point par seconde) ----------
// Pour trouver la vitesse sans avoir a tenir une allure stable : pendant une balade,
// on note chaque seconde la vitesse GPS du boitier et la derniere valeur de chaque
// identifiant CAN. Le tableau de bord cherche ensuite le champ qui suit le GPS.
#define SER_MAX_IDS   40
#define SER_BUF_BYTES 72000            // ~5 min a 23 identifiants
struct SerId { uint32_t id; uint8_t dlc; uint8_t last[8]; };
static SerId serIds[SER_MAX_IDS];
static volatile int serIdCount = 0;
static volatile bool serActive = false;
static uint8_t *serBuf = nullptr;      // serMax lignes de serCols x 8 octets
static float *serSpeed = nullptr;      // vitesse GPS (km/h), -1 sans position
static uint32_t *serTime = nullptr;    // ms depuis le debut de la balade
static int serCols = 0, serN = 0, serMax = 0;
static uint32_t serStartMs = 0;
static int serEvery = 1, serSkip = 0;  // 1 point garde sur serEvery (1 s, puis 2 s, 4 s...)

static void serTrack(const twai_message_t &m) {   // sous capMux
  int i = 0;
  for (; i < serIdCount; i++) if (serIds[i].id == m.identifier) break;
  if (i == serIdCount) {
    if (serIdCount >= SER_MAX_IDS) return;
    serIds[i].id = m.identifier;
    serIds[i].dlc = 0;
    memset(serIds[i].last, 0, 8);
    serIdCount = serIdCount + 1;
  }
  uint8_t dlc = m.data_length_code > 8 ? 8 : m.data_length_code;
  if (dlc > serIds[i].dlc) serIds[i].dlc = dlc;
  memcpy(serIds[i].last, m.data, dlc);
}

static void serStop() {
  serActive = false;
  free(serBuf); free(serSpeed); free(serTime);
  serBuf = nullptr; serSpeed = nullptr; serTime = nullptr;
  serCols = serN = serMax = 0;
  serEvery = 1; serSkip = 0;
}

static void serStart() {
  serStop();
  portENTER_CRITICAL(&capMux);
  serIdCount = 0;
  portEXIT_CRITICAL(&capMux);
  serStartMs = millis();
  serActive = true;
}

// Un point. Au premier, la liste des identifiants est figee (ceux vus depuis le debut).
static void serSample(float speedKmh) {
  if (!serActive) return;
  if (!serBuf) {
    portENTER_CRITICAL(&capMux);
    serCols = serIdCount;
    portEXIT_CRITICAL(&capMux);
    if (serCols == 0) return;
    serMax = SER_BUF_BYTES / (serCols * 8);
    if (serMax > 360) serMax = 360;
    serBuf = (uint8_t *)malloc((size_t)serMax * serCols * 8);
    serSpeed = (float *)malloc(serMax * sizeof(float));
    serTime = (uint32_t *)malloc(serMax * sizeof(uint32_t));
    if (!serBuf || !serSpeed || !serTime) {
      Serial.println("# Balade : memoire insuffisante");
      serStop();
      return;
    }
  }
  if (++serSkip < serEvery) return;
  serSkip = 0;
  if (serN >= serMax) {
    // Memoire pleine (sortie longue) : on garde un point sur deux et on espace les
    // suivants. La sortie entiere reste couverte, avec moins de points par minute.
    int k = 0;
    for (int j = 0; j < serN; j += 2, k++) {
      memmove(serBuf + (size_t)k * serCols * 8, serBuf + (size_t)j * serCols * 8, (size_t)serCols * 8);
      serSpeed[k] = serSpeed[j];
      serTime[k] = serTime[j];
    }
    serN = k;
    serEvery *= 2;
    Serial.printf("# Balade : memoire pleine, un point toutes les %d s\n", serEvery);
  }
  portENTER_CRITICAL(&capMux);
  for (int i = 0; i < serCols; i++) memcpy(serBuf + ((size_t)serN * serCols + i) * 8, serIds[i].last, 8);
  portEXIT_CRITICAL(&capMux);
  serSpeed[serN] = speedKmh;
  serTime[serN] = millis() - serStartMs;
  serN++;
}

static void decodeFrame(const twai_message_t &m) {
  portENTER_CRITICAL(&sigMux);
  CanSignal local[CAN_SIGNAL_COUNT];
  for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++) local[i] = sigs[i];
  portEXIT_CRITICAL(&sigMux);
  for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++) {
    const CanSignal &s = local[i];
    if (s.id == 0 || s.id != m.identifier) continue;
    if (s.startByte + s.lenBytes > m.data_length_code) continue;
    uint32_t raw = m.data[s.startByte];
    if (s.lenBytes == 2) {
      uint8_t a = m.data[s.startByte], b = m.data[s.startByte + 1];
      raw = s.bigEndian ? ((uint32_t)a << 8 | b) : ((uint32_t)b << 8 | a);
    }
    signalValue[i] = raw * s.scale + s.offset;
    signalSeenMs[i] = millis() | 1;
  }
}

// ---------- Voyants et defauts : etat normal appris, ecarts signales ----------
// Personne ne publie les trames de voyants BRP. Le boitier apprend donc l'etat normal du
// bus : pendant les 5 premieres minutes moteur tournant, il note pour chaque identifiant
// et chaque octet les bits deja vus a 1 (OU) et toujours a 1 (ET). Ensuite, un bit qui
// sort de cet etat normal (meme un instant) est un ecart : il est signale au serveur
// (identifiant, octet, valeur). Les compteurs et sommes de controle, qui bougent tout le
// temps pendant l'apprentissage, sont ignores d'office. Un identifiant jamais vu en marche
// normale (trame qui n'apparait qu'en cas de defaut) est signale aussi (octet 255).
// Le super-admin nomme ensuite les ecarts dans le panel (« Surchauffe »...).
#define W_MAX 48
#define W_LEARN_MS (5UL * 60UL * 1000UL)
#define W_EV_MAX 32
struct WId { uint32_t id; uint8_t dlc, bOr[8], bAnd[8]; };
struct WStore { uint32_t magic; int32_t epoch; uint32_t learnMs; uint8_t done, n; WId ids[W_MAX]; };
struct WAct { uint32_t id, lastMs; uint8_t byte, val, dev; };   // ecart en cours
struct WEv { uint32_t ms, id; uint8_t byte, val, dev, on; };    // a envoyer au serveur
static WStore ws;
static WAct wAct[W_EV_MAX];
static WEv wEv[W_EV_MAX];
static int wActN = 0, wEvN = 0;
static volatile bool wEngine = false;         // moteur tournant, mis a jour chaque seconde (regime)
static portMUX_TYPE wMux = portMUX_INITIALIZER_UNLOCKED;
#define W_MAGIC 0x4E585731

static void wPush(uint32_t id, uint8_t b, uint8_t val, uint8_t dev, bool on) {
  if (wEvN == W_EV_MAX) { memmove(wEv, wEv + 1, (W_EV_MAX - 1) * sizeof(WEv)); wEvN--; }
  wEv[wEvN++] = {millis(), id, b, val, dev, (uint8_t)on};
}
static int wActFind(uint32_t id, uint8_t b) {
  for (int i = 0; i < wActN; i++) if (wAct[i].id == id && wAct[i].byte == b) return i;
  return -1;
}
static void wActSeen(uint32_t id, uint8_t b, uint8_t val, uint8_t dev) {
  int a = wActFind(id, b);
  if (a >= 0) { wAct[a].lastMs = millis(); wAct[a].val = val; wAct[a].dev |= dev; return; }
  if (wActN == W_EV_MAX) return;
  wAct[wActN++] = {id, millis(), b, val, dev};
  wPush(id, b, val, dev, true);
}

static void watchFrame(const twai_message_t &m) {
  if (!wEngine || m.extd) return;
  portENTER_CRITICAL(&wMux);
  int i = -1;
  for (int k = 0; k < ws.n; k++) if (ws.ids[k].id == m.identifier) { i = k; break; }
  int dlc = min((int)m.data_length_code, 8);
  if (!ws.done) {
    if (i < 0 && ws.n < W_MAX) {
      i = ws.n++;
      ws.ids[i].id = m.identifier;
      ws.ids[i].dlc = dlc;
      memset(ws.ids[i].bOr, 0x00, 8);
      memset(ws.ids[i].bAnd, 0xFF, 8);
    }
    if (i >= 0) for (int b = 0; b < dlc; b++) { ws.ids[i].bOr[b] |= m.data[b]; ws.ids[i].bAnd[b] &= m.data[b]; }
  } else if (i < 0) {
    wActSeen(m.identifier, 255, 0, 0);          // identifiant inconnu en marche normale
  } else {
    WId &w = ws.ids[i];
    for (int b = 0; b < dlc; b++) {
      uint8_t d = m.data[b];
      uint8_t dev = (d & ~w.bOr[b]) | (~d & w.bAnd[b]);
      if (dev) wActSeen(m.identifier, b, d, dev);
    }
  }
  portEXIT_CRITICAL(&wMux);
}

// Chaque tour de boucle : fin d'apprentissage, ecarts disparus depuis 3 s.
static void watchTick() {
  static uint32_t last = 0;
  uint32_t now = millis();
  uint32_t dt = last ? min(now - last, (uint32_t)2000) : 0;
  last = now;
  bool save = false;
  portENTER_CRITICAL(&wMux);
  if (!wEngine) {
    wActN = 0;                                  // moteur arrete : on repart de zero
  } else if (!ws.done) {
    ws.learnMs += dt;
    if (ws.learnMs >= W_LEARN_MS && ws.n) { ws.done = 1; save = true; }
  } else {
    for (int a = 0; a < wActN;) {
      if (now - wAct[a].lastMs > 3000) {
        wPush(wAct[a].id, wAct[a].byte, wAct[a].val, wAct[a].dev, false);
        wAct[a] = wAct[--wActN];
      } else a++;
    }
  }
  portEXIT_CRITICAL(&wMux);
  if (save) {
    prefs.putBytes("watch", &ws, sizeof(ws));
    Serial.printf("# Etat normal du bus appris : %u identifiants surveilles\n", ws.n);
  }
}

static void watchReset(int32_t epoch) {
  portENTER_CRITICAL(&wMux);
  memset(&ws, 0, sizeof(ws));
  ws.magic = W_MAGIC;
  ws.epoch = epoch;
  wActN = 0;
  wEvN = 0;
  portEXIT_CRITICAL(&wMux);
  prefs.putBytes("watch", &ws, sizeof(ws));
  Serial.printf("# Voyants : apprentissage de l'etat normal (re)commence (epoque %ld)\n", (long)epoch);
}

static void loadWatch() {
  if (prefs.getBytesLength("watch") == sizeof(ws)) prefs.getBytes("watch", &ws, sizeof(ws));
  if (ws.magic != W_MAGIC) { memset(&ws, 0, sizeof(ws)); ws.magic = W_MAGIC; }
  Serial.printf("Voyants : %s (%u identifiants)\n", ws.done ? "etat normal appris" : "apprentissage en cours", ws.n);
}

// Ajoute au message l'etat de l'apprentissage et les ecarts en attente (et vide la file).
static void addWatch(JsonDocument &doc) {
  WEv ev[W_EV_MAX];
  int n;
  portENTER_CRITICAL(&wMux);
  n = wEvN;
  memcpy(ev, wEv, n * sizeof(WEv));
  wEvN = 0;
  doc["watch_ep"] = ws.epoch;
  doc["watch_pct"] = ws.done ? 100 : (int)(ws.learnMs * 100UL / W_LEARN_MS);
  portEXIT_CRITICAL(&wMux);
  if (!n) return;
  uint32_t now = millis();
  JsonArray a = doc["can_ev"].to<JsonArray>();
  for (int i = 0; i < n; i++) {
    JsonArray e = a.add<JsonArray>();
    e.add(now - ev[i].ms);
    e.add(ev[i].id);
    e.add(ev[i].byte);
    e.add(ev[i].val);
    e.add(ev[i].dev);
    e.add(ev[i].on);
  }
}

// Reponse serveur : « watch_ep » change = reapprendre l'etat normal (demande du panel).
static void applyWatchFromServer(JsonDocument &r) {
  if (!r["watch_ep"].is<int>()) return;
  int32_t ep = r["watch_ep"].as<int>();
  if (ep != ws.epoch) watchReset(ep);
}

// Vide la file de reception. Renvoie le nombre de trames lues.
static int pollCan(File *log = nullptr) {
  twai_message_t m;
  int n = 0;
  while (twai_receive(&m, 0) == ESP_OK) {
    n++;
    canFrameCount++;
    lastCanMs = millis() | 1;
    if (m.rtr) continue;
    decodeFrame(m);
    watchFrame(m);
    if (capRecording) capAdd(m);
    if (serActive) {
      portENTER_CRITICAL(&capMux);
      serTrack(m);
      portEXIT_CRITICAL(&capMux);
    }
#if SNIFFER_WEB
    if (snifferMode) snifweb::onFrame(m);
#endif
    if (log) {
      char line[80];
      int len = snprintf(line, sizeof(line), "%lu,%lX,%d,%d", (unsigned long)millis(),
                         (unsigned long)m.identifier, m.extd ? 1 : 0, m.data_length_code);
      for (int i = 0; i < m.data_length_code && i < 8; i++)
        len += snprintf(line + len, sizeof(line) - len, ",%02X", m.data[i]);
#if SNIFFER_SERIAL_FRAMES
      // A 115200 bauds le port serie ne passe que ~250 lignes/s : sur un vrai bus
      // (plusieurs centaines de trames/s) il bloquerait la boucle et ferait perdre
      // des trames. Desactive par defaut, la carte SD garde tout.
      Serial.println(line);
#endif
      if (*log) log->println(line);
    }
  }
  return n;
}

static bool canAlive() {
  return lastCanMs != 0 && (millis() - lastCanMs) < (uint32_t)CAN_SILENCE_S * 1000UL;
}

// Valeur d'un signal si elle a ete recue il y a moins de 5 s.
static bool signalFresh(size_t i, float &out) {
  if (signalSeenMs[i] == 0 || millis() - signalSeenMs[i] > 5000) return false;
  out = signalValue[i];
  return true;
}

static bool engineRunning() {
  for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++) {
    if (strcmp(sigs[i].name, "rpm") == 0 && sigs[i].id != 0) {
      float rpm;
      return signalFresh(i, rpm) && rpm > 300;
    }
  }
  // Regime pas encore decode : par prudence, bus actif = moteur considere en marche.
  return canAlive();
}

static void modemPowerOn();   // definie plus bas (section Modem)
static void startSnifferNetTask();   // definie plus bas : GPS + signe de vie au serveur

// ---------- Mode sniffer ----------
static void snifferLoop() {
  SPI.begin(SD_SCLK_PIN, SD_MISO_PIN, SD_MOSI_PIN, SD_CS_PIN);
  File log;
  char name[24] = "";
  if (SD.begin(SD_CS_PIN)) {
    for (int i = 0; i < 1000; i++) {
      snprintf(name, sizeof(name), "/can_%03d.csv", i);
      if (!SD.exists(name)) break;
    }
    log = SD.open(name, FILE_WRITE);
    Serial.printf("# Enregistrement sur la carte SD : %s\n", name);
  } else {
    Serial.println("# Pas de carte SD : sortie sur le port serie uniquement");
  }
  Serial.println("ms,id,ext,dlc,b0,b1,b2,b3,b4,b5,b6,b7");
  if (log) log.println("ms,id,ext,dlc,b0,b1,b2,b3,b4,b5,b6,b7");
#if SNIFFER_WEB
  snifweb::begin(&canFrameCount, (bool)log, name);
#endif
  // Le modem (GPS + signe de vie au serveur) vit dans une tache a part : ses
  // attentes de plusieurs secondes ne bloquent jamais la lecture du bus CAN.
  startSnifferNetTask();

  uint32_t lastFlush = 0, lastStatus = 0;
#if CAN_SELFTEST
  Serial.println("# !!! CAN_SELFTEST : le boitier EMET des trames de test. Ne pas brancher sur le jet-ski !");
  uint32_t lastTx = 0;
  uint16_t fakeRpm = 800;
  int8_t rpmStep = 25;
  uint8_t counter = 0;
#endif
  for (;;) {
#if CAN_SELFTEST
    // Trames de test : 0x102 = "regime" (octets 2-3, gros-boutiste, x4) qui monte
    // et descend entre 800 et 6000 tr/min + compteur ; 0x3A0 = valeurs fixes.
    if (millis() - lastTx >= 50) {
      lastTx = millis();
      fakeRpm += rpmStep;
      if (fakeRpm >= 6000 || fakeRpm <= 800) rpmStep = -rpmStep;
      twai_message_t tx = {};
      tx.self = 1;                       // se recevoir soi-meme
      tx.identifier = 0x102;
      tx.data_length_code = 8;
      uint16_t raw = fakeRpm * 4;
      tx.data[0] = 0x00; tx.data[1] = 0x10;
      tx.data[2] = raw >> 8; tx.data[3] = raw & 0xFF;
      tx.data[4] = 0x00; tx.data[5] = 0xC5;
      tx.data[6] = counter++ & 0x0F;
      tx.data[7] = tx.data[2] ^ tx.data[3] ^ tx.data[6];   // faux checksum
      twai_transmit(&tx, 0);
      if ((counter & 7) == 0) {
        twai_message_t fixed = {};
        fixed.self = 1;
        fixed.identifier = 0x3A0;
        fixed.data_length_code = 4;
        fixed.data[0] = 0x5A; fixed.data[1] = 0x00; fixed.data[2] = 0x64; fixed.data[3] = 0x01;
        twai_transmit(&fixed, 0);
      }
    }
#endif
    pollCan(&log);
    uint32_t now = millis();
    if (log && now - lastFlush > 1000) {
      log.flush();
      lastFlush = now;
    }
#if SNIFFER_WEB
    static uint32_t lastWebStat = 0;
    static twai_status_info_t webSt = {};
    if (now - lastWebStat > 500) { twai_get_status_info(&webSt); lastWebStat = now; }
    snifweb::loop(webSt.bus_error_count, webSt.rx_missed_count);
#endif
    if (now - lastStatus > 5000) {
      lastStatus = now;
      twai_status_info_t st;
      twai_get_status_info(&st);
      // Beaucoup d'erreurs et 0 trame = mauvais debit (essayer 250) ou CAN-H/CAN-L inverses.
      Serial.printf("# accu du boitier : %.2f V\n", boardVolts(BOARD_BAT_ADC));
      // Controle de la broche de mesure : selon la version de la carte, l'accu peut etre
      // relie a une autre entree. Avec un accu charge, la bonne affiche ~4 V.
      Serial.printf("# adc x2 : io34 %.2f  io35 %.2f  io36 %.2f  io39 %.2f\n", boardVolts(34), boardVolts(35),
                    boardVolts(36), boardVolts(39));
      Serial.printf("# trames=%lu erreurs_bus=%lu perdues=%lu\n", (unsigned long)canFrameCount,
                    (unsigned long)st.bus_error_count, (unsigned long)st.rx_missed_count);
      digitalWrite(LED_PIN, !digitalRead(LED_PIN));
    }
    delay(1);
  }
}

// ---------- Relais anti-demarrage ----------
static void relayWrite(bool inhibit) {
#if RELAY_PIN >= 0
  gpio_hold_dis((gpio_num_t)RELAY_PIN);
  pinMode(RELAY_PIN, OUTPUT);
  digitalWrite(RELAY_PIN, inhibit ? HIGH : LOW);
#endif
  inhibitActive = inhibit;
}

// Regle de securite : on ne BLOQUE jamais pendant que le moteur tourne.
// Le deblocage, lui, est toujours immediat.
static void applyInhibit() {
  if (inhibitWanted == inhibitActive) return;
  if (inhibitWanted && engineRunning()) return;   // on attendra l'arret du moteur
  relayWrite(inhibitWanted);
  prefs.putBool("inhibit", inhibitActive);
}

// ---------- Anti-collision (radio directe entre modules) ----------
// Couche RADIO uniquement. Le calcul du risque est dans collision.h (teste a part).
#if COLLISION_ENABLE
struct __attribute__((packed)) Beacon {
  uint32_t magic;
  char id[12];
  double lat, lon;
  float speed_mps, heading_deg;
  float radius_m;          // rayon de securite de CE jet-ski
  uint32_t seq;
};
static const uint32_t BEACON_MAGIC = 0x5EAD0C02;  // +1 : le format a change (rayon)
static uint8_t BCAST_ADDR[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

struct Peer { char id[12]; CraftState st; float radius; uint32_t lastMs; };
static Peer peers[8];
static CraftState ownState = {0, 0, 0, 0, false};
static float collisionRadius = COLLISION_RADIUS_M;   // notre propre rayon (reglable)
static uint32_t ownSeq = 0, lastBeaconMs = 0, lastBuzzToggleMs = 0;
static bool buzzOn = false;

// arduino-esp32 2.0.x : rappel de reception (mac, data, len).
static void onBeacon(const uint8_t *, const uint8_t *data, int len) {
  if (len != (int)sizeof(Beacon)) return;
  Beacon b;
  memcpy(&b, data, sizeof(b));
  if (b.magic != BEACON_MAGIC) return;
  if (strncmp(b.id, devId.c_str(), sizeof(b.id)) == 0) return;  // ignorer son propre echo
  int slot = -1, freeSlot = -1;
  for (int i = 0; i < 8; i++) {
    if (peers[i].lastMs && strncmp(peers[i].id, b.id, sizeof(b.id)) == 0) { slot = i; break; }
    if (!peers[i].lastMs && freeSlot < 0) freeSlot = i;
  }
  if (slot < 0) slot = (freeSlot >= 0) ? freeSlot : 0;
  strncpy(peers[slot].id, b.id, sizeof(peers[slot].id));
  peers[slot].st = {b.lat, b.lon, b.speed_mps, b.heading_deg, true};
  peers[slot].radius = b.radius_m;
  peers[slot].lastMs = millis() | 1;
}

static void collisionInit() {
#if BUZZER_PIN >= 0
  pinMode(BUZZER_PIN, OUTPUT);
  digitalWrite(BUZZER_PIN, LOW);
#endif
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  esp_wifi_set_channel(1, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) { Serial.println("ESP-NOW : echec init"); return; }
  esp_now_register_recv_cb(onBeacon);
  esp_now_peer_info_t p = {};
  memcpy(p.peer_addr, BCAST_ADDR, 6);
  p.channel = 1;
  p.encrypt = false;
  esp_now_add_peer(&p);
}

static void collisionBroadcast() {
  if (!ownState.valid) return;
  Beacon b = {BEACON_MAGIC, {0}, ownState.lat, ownState.lon,
              ownState.speed_mps, ownState.heading_deg, collisionRadius, ++ownSeq};
  strncpy(b.id, devId.c_str(), sizeof(b.id));
  esp_now_send(BCAST_ADDR, (uint8_t *)&b, sizeof(b));
}

// Renvoie le niveau de risque le plus eleve parmi les modules entendus recemment.
static int collisionWorst() {
  int worst = 0;
  Threat wt = {0, 0, 0, 0, 0};
  for (int i = 0; i < 8; i++) {
    if (!peers[i].lastMs || millis() - peers[i].lastMs > PEER_STALE_MS) continue;
    // alerte quand les deux rayons se touchent : distance < somme des rayons
    Threat t = assessThreat(ownState, peers[i].st, collisionRadius + peers[i].radius);
    if (t.level > worst) { worst = t.level; wt = t; }
  }
  if (worst && millis() - lastBeaconMs < 50) {  // trace de temps en temps
    Serial.printf("COLLISION niveau %d  dist=%.0fm  rappr=%.1fm/s\n", worst, wt.distance_m,
                  wt.range_rate_mps);
  }
  return worst;
}

// Buzzer : eteint (0), bip lent (vigilance), bip rapide (imminent).
static void buzzerUpdate(int level) {
#if BUZZER_PIN >= 0
  uint32_t period = (level >= 2) ? 150 : (level == 1 ? 600 : 0);
  if (period == 0) {
    if (buzzOn) { digitalWrite(BUZZER_PIN, LOW); buzzOn = false; }
    return;
  }
  if (millis() - lastBuzzToggleMs >= period) {
    buzzOn = !buzzOn;
    digitalWrite(BUZZER_PIN, buzzOn ? HIGH : LOW);
    lastBuzzToggleMs = millis();
  }
#endif
}

// A appeler souvent quand le moteur tourne : diffuse, evalue, pilote le buzzer.
#if COLLISION_LOG
static void collisionLogTick();   // definie plus bas
#endif

static void collisionTick() {
  uint32_t now = millis();
  if (now - lastBeaconMs >= (uint32_t)(1000 / COLLISION_TX_HZ)) {
    collisionBroadcast();
    lastBeaconMs = now;
  }
  int level = collisionWorst();
  buzzerUpdate(level);
#if THROTTLE_LIMIT_ENABLE
  bool fresh = false;
  for (int i = 0; i < 8; i++)
    if (peers[i].lastMs && millis() - peers[i].lastMs <= PEER_STALE_MS) { fresh = true; break; }
  throttleApply(level, !fresh);     // !fresh = fail-safe : plus de donnees -> operateur maitre
#endif
#if COLLISION_LOG
  collisionLogTick();
#endif
}

// Met a jour son propre etat depuis un point GPS ; le cap est deduit du deplacement.
static void collisionSetOwn(double lat, double lon, float speed_mps) {
  if (ownState.valid) {
    double dx = (lon - ownState.lon) * cos(lat * M_PI / 180.0);
    double dy = (lat - ownState.lat);
    if (fabs(dx) + fabs(dy) > 1e-7)
      ownState.heading_deg = fmod(atan2(dx, dy) * 180.0 / M_PI + 360.0, 360.0);
  }
  ownState.lat = lat;
  ownState.lon = lon;
  ownState.speed_mps = speed_mps;
  ownState.valid = true;
}

#if COLLISION_LOG
static bool collLogReady = false;
static uint32_t lastLogMs = 0;

static void collisionLogInit() {
  SPI.begin(SD_SCLK_PIN, SD_MISO_PIN, SD_MOSI_PIN, SD_CS_PIN);
  if (!SD.begin(SD_CS_PIN)) {
    Serial.println("Journal collision : pas de carte SD (sortie serie seule)");
    return;
  }
  collLogReady = true;
  if (!SD.exists("/collision_log.csv")) {
    File f = SD.open("/collision_log.csv", FILE_WRITE);
    if (f) { f.println("ms,peer,dist_m,range_rate_mps,tcpa_s,dcpa_m,level,would_act"); f.close(); }
  }
}

// Journalise (~2 Hz) toute menace >= niveau 1, SANS jamais agir sur le jet-ski.
// would_act = 1 marque les instants ou un systeme actif "aurait agi" : c'est ce
// chiffre qu'on analyse apres coup pour juger des faux positifs.
static void collisionLogTick() {
  if (millis() - lastLogMs < 500) return;
  lastLogMs = millis();
  File f;
  if (collLogReady) f = SD.open("/collision_log.csv", FILE_APPEND);
  for (int i = 0; i < 8; i++) {
    if (!peers[i].lastMs || millis() - peers[i].lastMs > PEER_STALE_MS) continue;
    Threat t = assessThreat(ownState, peers[i].st, collisionRadius + peers[i].radius);
    if (t.level < 1) continue;
    int wouldAct = (t.level >= COLLISION_ACTION_LEVEL) ? 1 : 0;
    char line[128];
    snprintf(line, sizeof(line), "%lu,%s,%.0f,%.1f,%.1f,%.0f,%d,%d", (unsigned long)millis(),
             peers[i].id, t.distance_m, t.range_rate_mps, t.tcpa_s, t.dcpa_m, t.level, wouldAct);
    Serial.print("JOURNAL ");
    Serial.println(line);
    if (f) f.println(line);
  }
  if (f) f.close();
}
#endif  // COLLISION_LOG

#if THROTTLE_LIMIT_ENABLE
// Limiteur de gaz EN SERIE (engins sans pilote). Lit la commande PWM de la
// telecommande, la ressort plafonnee. Ne peut que REDUIRE, jamais augmenter.
static volatile uint32_t thrInRiseUs = 0;
static volatile uint32_t thrInPulseUs = THROTTLE_MIN_US;

static void IRAM_ATTR onThrottleIn() {
  if (digitalRead(THROTTLE_IN_PIN)) {
    thrInRiseUs = micros();
  } else {
    uint32_t w = micros() - thrInRiseUs;
    if (w >= 700 && w <= 2300) thrInPulseUs = w;   // impulsion servo plausible
  }
}

static ThrottleCfg throttleCfg = {THROTTLE_CAP_L1, THROTTLE_HOLD_L2};

static void throttleInit() {
#if BYPASS_RELAY_PIN >= 0
  pinMode(BYPASS_RELAY_PIN, OUTPUT);
  digitalWrite(BYPASS_RELAY_PIN, LOW);  // contournement : recepteur -> servo en direct
#endif
  pinMode(THROTTLE_IN_PIN, INPUT);
  attachInterrupt(digitalPinToInterrupt(THROTTLE_IN_PIN), onThrottleIn, CHANGE);
  ledcSetup(6, 50, 16);                 // canal 6, 50 Hz (servo), 16 bits
  ledcAttachPin(THROTTLE_OUT_PIN, 6);
  // On laisse passer un instant la commande operateur avant de prendre la main,
  // le temps d'avoir une largeur d'impulsion valide.
  delay(60);
#if BYPASS_RELAY_PIN >= 0
  digitalWrite(BYPASS_RELAY_PIN, HIGH); // module en controle (sortie plafonnee vers le servo)
#endif
}

// Rend le servo a la telecommande (contournement direct). Appele avant la veille.
static void throttleRelease() {
#if BYPASS_RELAY_PIN >= 0
  digitalWrite(BYPASS_RELAY_PIN, LOW);
#endif
}

static int pulseToPct(uint32_t us) {
  if (us <= THROTTLE_MIN_US) return 0;
  if (us >= THROTTLE_MAX_US) return 100;
  return (int)((us - THROTTLE_MIN_US) * 100 / (THROTTLE_MAX_US - THROTTLE_MIN_US));
}

static void writeThrottlePct(int pct) {
  if (pct < 0) pct = 0;
  if (pct > 100) pct = 100;
  uint32_t us = THROTTLE_MIN_US + (uint32_t)(THROTTLE_MAX_US - THROTTLE_MIN_US) * pct / 100;
  ledcWrite(6, (uint32_t)((uint64_t)us * 65535UL / 20000UL));   // periode servo 20 ms
}

// Calcule et applique le gaz de sortie pour le niveau courant.
static void throttleApply(int level, bool linkStale) {
  int opPct = pulseToPct(thrInPulseUs);
  writeThrottlePct(throttleOutputPct(opPct, level, linkStale, throttleCfg));
}
#endif  // THROTTLE_LIMIT_ENABLE
#endif  // COLLISION_ENABLE

// ---------- Modem ----------
static void modemPowerOn() {
  pinMode(MODEM_FLIGHT_PIN, OUTPUT);
  digitalWrite(MODEM_FLIGHT_PIN, HIGH);           // sortie du mode avion
  pinMode(MODEM_PWRKEY_PIN, OUTPUT);
  digitalWrite(MODEM_PWRKEY_PIN, HIGH);
  delay(300);
  digitalWrite(MODEM_PWRKEY_PIN, LOW);
  pinMode(MODEM_DTR_PIN, OUTPUT);
  digitalWrite(MODEM_DTR_PIN, LOW);               // modem eveille
  SerialAT.setRxBufferSize(4096);                // mise a jour a distance : lectures de 2 Ko
  SerialAT.begin(115200, SERIAL_8N1, MODEM_RX_PIN, MODEM_TX_PIN);
}

static bool modemConnect() {
  if (!modemReady) {
    modemPowerOn();
    bool up = false;
    for (int i = 0; i < 30 && !up; i++) {         // le SIM7600 met ~15 s a demarrer
      up = modem.testAT(1000);
      pollCan();
    }
    if (!up || !modem.init()) {
      Serial.println("Modem injoignable");
      return false;
    }
    modem.enableGPS();
    modemReady = true;
  }
  if (!modem.isNetworkConnected() && !modem.waitForNetwork(60000L)) {
    Serial.println("Pas de reseau cellulaire");
    return false;
  }
  if (!modem.isGprsConnected() && !modem.gprsConnect(APN, APN_USER, APN_PASS)) {
    Serial.println("Echec connexion data (APN ?)");
    return false;
  }
  return true;
}

// ---------- Veille connectee du modem ----------
// Au lieu d'eteindre le modem (30 a 60 s pour tout relancer), on le met en veille :
// il reste accroche au reseau, connexion internet ouverte, pour ~2-3 mA. Au reveil,
// il repond en quelques dizaines de ms et le boitier peut envoyer tout de suite.
static bool modemSleeping = false;
static void modemSleep() {
  if (!modemReady) return;
  modem.disableGPS();                              // le GNSS consommerait 30 a 40 mA
  modem.sendAT(GF("+CSCLK=1"));                    // veille commandee par DTR
  modem.waitResponse(1000);
  digitalWrite(MODEM_DTR_PIN, HIGH);
  modemSleeping = true;
}
static bool modemWake() {
  if (!modemSleeping) return modemReady;
  digitalWrite(MODEM_DTR_PIN, LOW);
  modemSleeping = false;
  bool up = false;
  uint32_t t0 = millis();
  while (!up && millis() - t0 < 3000) up = modem.testAT(150);
  if (!up) {
    Serial.println("# Modem : pas de reponse au reveil, redemarrage du modem");
    modemReady = false;
    return false;
  }
  modem.sendAT(GF("+CSCLK=0"));
  modem.waitResponse(1000);
  modem.enableGPS();
  Serial.printf("# Modem reveille en %lu ms\n", (unsigned long)(millis() - t0));
  return true;
}

// POST HTTPS via la pile HTTP(S) integree au SIM7600 (le TLS est fait par le modem).
// Envoie la requete ; status et len (taille de la reponse) en retour. L'appelant lit
// la reponse avec +HTTPREAD puis ferme avec httpEnd().
static bool httpPostSend(const String &body, int &status, int &len) {
  status = 0;
  len = 0;
  modem.sendAT(GF("+HTTPTERM"));
  modem.waitResponse(2000);
  // Contexte TLS 0 : toutes versions TLS, pas de verification du certificat,
  // et SNI active (Supabase/Cloudflare refuse la poignee de main sans SNI :
  // sinon +HTTPACTION renvoie 715).
  modem.sendAT(GF("+CSSLCFG=\"sslversion\",0,4"));
  modem.waitResponse(2000);
  modem.sendAT(GF("+CSSLCFG=\"authmode\",0,0"));
  modem.waitResponse(2000);
  modem.sendAT(GF("+CSSLCFG=\"enableSNI\",0,1"));
  if (modem.waitResponse(2000) != 1) Serial.println("# modem : SNI non supporte par ce firmware");
  modem.sendAT(GF("+HTTPINIT"));
  if (modem.waitResponse(10000) != 1) return false;

  modem.sendAT(GF("+HTTPPARA=\"URL\",\""), INGEST_URL, GF("\""));
  if (modem.waitResponse(5000) != 1) return false;
  modem.sendAT(GF("+HTTPPARA=\"SSLCFG\",0"));
  modem.waitResponse(5000);
  modem.sendAT(GF("+HTTPPARA=\"CONTENT\",\"application/json\""));
  if (modem.waitResponse(5000) != 1) return false;
  modem.sendAT(GF("+HTTPDATA="), body.length(), GF(",10000"));
  if (modem.waitResponse(10000, GF("DOWNLOAD")) != 1) return false;
  SerialAT.print(body);
  if (modem.waitResponse(10000) != 1) return false;
  modem.sendAT(GF("+HTTPACTION=1"));
  if (modem.waitResponse(10000) != 1) return false;
  if (modem.waitResponse(60000, GF("+HTTPACTION: 1,")) != 1) return false;
  status = SerialAT.readStringUntil(',').toInt();
  len = SerialAT.readStringUntil('\n').toInt();
  return true;
}

static void httpEnd() {
  modem.sendAT(GF("+HTTPTERM"));
  modem.waitResponse(2000);
}

static int httpReadBinary(uint32_t off, uint32_t n, uint8_t *dst);

static bool httpsPost(const String &body, String &response, int &status) {
  response = "";
  int len = 0;
  bool ok = httpPostSend(body, status, len);
  if (ok && len > 1024 && len <= 16384) {
    // Longue reponse (zones interdites, decodage) : lue par morceaux de 1 Ko.
    uint8_t *buf = (uint8_t *)malloc(len + 1);
    int got = 0;
    while (buf && got < len) {
      int n = httpReadBinary(got, min(1024, len - got), buf + got);
      if (n <= 0) break;
      got += n;
    }
    if (buf && got == len) {
      buf[len] = 0;
      response = (const char *)buf;
    } else {
      Serial.printf("# Reponse longue illisible : %d/%d octets\n", got, len);
    }
    free(buf);
  } else if (ok && len > 0) {
    if (len > 1024) len = 1024;
    modem.sendAT(GF("+HTTPREAD=0,"), len);
    // Selon la version du modem, l'entete de reponse varie : on lit tout jusqu'au
    // marqueur de fin puis on isole l'objet JSON.
    String raw;
    uint32_t t0 = millis();
    while (millis() - t0 < 10000 && raw.indexOf("+HTTPREAD: 0") < 0) {
      while (SerialAT.available()) raw += (char)SerialAT.read();
      delay(5);
    }
    int a = raw.indexOf('{'), b = raw.lastIndexOf('}');
    if (a >= 0 && b > a) response = raw.substring(a, b + 1);
  }
  httpEnd();
  return ok;
}

// ---------- Mise a jour du firmware a distance ----------
// Version = 16 premiers caracteres de l'empreinte SHA-256 de l'ELF, gravee par esptool
// dans chaque .bin : le tableau de bord la lit dans le fichier, le boitier dans sa flash.
static const char *fwVersion() {
  static char v[17] = "";
  if (!v[0]) esp_ota_get_app_elf_sha256(v, sizeof(v));
  return v;
}

static String otaError;          // dernier echec, envoye au prochain contact
static String otaTriedV;
static uint8_t otaTries = 0;

// Lit n octets binaires de la reponse HTTP a partir de off (+HTTPREAD=off,n).
static int httpReadBinary(uint32_t off, uint32_t n, uint8_t *dst) {
  while (SerialAT.available()) SerialAT.read();
  modem.sendAT(GF("+HTTPREAD="), off, ',', n);
  String line;
  int count = -1;
  uint32_t t0 = millis();
  while (millis() - t0 < 10000 && count < 0) {
    if (!SerialAT.available()) { delay(1); continue; }
    char c = SerialAT.read();
    if (c != '\n') { if (line.length() < 64) line += c; continue; }
    line.trim();
    // « +HTTPREAD: 2048 » ou « +HTTPREAD: DATA,2048 » selon la version du modem.
    if (line.startsWith("+HTTPREAD:")) {
      int p = max(line.lastIndexOf(','), line.indexOf(':'));
      int v = line.substring(p + 1).toInt();
      if (v > 0) count = v;
    } else if (line == "ERROR") {
      Serial.printf("# HTTPREAD %lu,%lu : ERROR\n", (unsigned long)off, (unsigned long)n);
      return -1;
    }
    line = "";
  }
  if (count <= 0 || (uint32_t)count > n) {
    Serial.printf("# HTTPREAD %lu,%lu : pas de donnees (%d)\n", (unsigned long)off, (unsigned long)n, count);
    return -1;
  }
  int got = 0;
  t0 = millis();
  while (got < count && millis() - t0 < 10000) {
    int a = SerialAT.available();
    if (a <= 0) { delay(1); continue; }
    got += SerialAT.readBytes(dst + got, min(a, count - got));
  }
  modem.waitResponse(3000, GF("+HTTPREAD: 0"));
  if (got != count) Serial.printf("# HTTPREAD %lu : %d/%d octets\n", (unsigned long)off, got, count);
  return got == count ? got : -1;
}

// Demande un morceau du firmware cible a la fonction ingest.
static bool otaFetchChunk(const char *v, uint32_t off, uint32_t len, uint8_t *dst) {
  String body = String("{\"device_id\":\"") + devId + "\",\"key\":\"" + devKey + "\",\"ota_chunk\":{\"v\":\"" +
                v + "\",\"off\":" + String(off) + ",\"len\":" + String(len) + "}}";
  int status = 0, rlen = 0;
  bool ok = httpPostSend(body, status, rlen) && status == 200 && rlen == (int)len;
  uint32_t got = 0;
  while (ok && got < len) {
    int n = httpReadBinary(got, min(len - got, (uint32_t)1024), dst + got);
    if (n <= 0) ok = false;
    else got += n;
  }
  httpEnd();
  if (!ok) Serial.printf("# Mise a jour : morceau %lu en echec (HTTP %d, %d octets)\n", (unsigned long)off, status, rlen);
  return ok && got == len;
}

static void runOta(const char *v, uint32_t size, const char *sum) {
  Serial.printf("# Mise a jour : telechargement de %s (%lu octets)\n", v, (unsigned long)size);
  uint32_t chunk = 32768;
  uint8_t *buf = (uint8_t *)malloc(chunk);
  if (!buf) { chunk = 8192; buf = (uint8_t *)malloc(chunk); }
  if (!buf) { otaError = "memoire insuffisante"; return; }
  if (!Update.begin(size)) { free(buf); otaError = "place insuffisante en flash"; return; }
  mbedtls_sha256_context sh;
  mbedtls_sha256_init(&sh);
  mbedtls_sha256_starts_ret(&sh, 0);
  uint32_t off = 0, t0 = millis();
  bool ok = true;
  while (off < size) {
    uint32_t n = min(chunk, size - off);
    bool got = false;
    for (int t = 0; t < 3 && !got; t++) got = otaFetchChunk(v, off, n, buf);
    if (!got) { otaError = "telechargement interrompu a " + String(off * 100 / size) + " %"; ok = false; break; }
    mbedtls_sha256_update_ret(&sh, buf, n);
    if (Update.write(buf, n) != n) { otaError = "ecriture en flash"; ok = false; break; }
    off += n;
    Serial.printf("# Mise a jour : %lu %%\n", (unsigned long)(off * 100 / size));
  }
  free(buf);
  uint8_t h[32];
  mbedtls_sha256_finish_ret(&sh, h);
  mbedtls_sha256_free(&sh);
  if (ok) {
    char hex[65];
    for (int i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", h[i]);
    if (strcasecmp(hex, sum) != 0) { otaError = "fichier corrompu (empreinte)"; ok = false; }
  }
  if (!ok) {
    Update.abort();
    Serial.printf("# Mise a jour : ECHEC (%s)\n", otaError.c_str());
    return;
  }
  if (!Update.end(true)) {
    otaError = String("image refusee (") + Update.errorString() + ")";
    Serial.printf("# Mise a jour : ECHEC (%s)\n", otaError.c_str());
    return;
  }
  Serial.printf("# Mise a jour installee en %lu s, redemarrage\n", (unsigned long)((millis() - t0) / 1000));
  Serial.flush();
  delay(500);
  ESP.restart();
}

static String capStep;                       // etape en cours ("" = aucune)

// Consigne de mise a jour dans la reponse serveur : {"ota":{"v":"...","size":N,"sum":"sha256"}}
static void handleOta(JsonDocument &r) {
  const char *v = r["ota"]["v"] | "";
  uint32_t size = r["ota"]["size"] | 0;
  const char *sum = r["ota"]["sum"] | "";
  if (!v[0]) { otaError = ""; return; }           // rien a faire : l'erreur a ete transmise
  if (strcmp(v, fwVersion()) == 0 || size < 1024 || strlen(sum) != 64) return;
  if (engineRunning()) return;                    // jamais moteur tournant : on attendra l'arret
  if (capStep.length()) return;                   // ni pendant une etape de decodage
  if (otaTriedV != v) { otaTriedV = v; otaTries = 0; }
  if (otaTries >= 3) return;                      // 3 essais par demarrage, puis on attend
  otaTries++;
  otaError = "";
  runOta(v, size, sum);
}

static float readBatteryVolts() {
#if VBAT_ADC_PIN >= 0
  uint32_t mv = 0;
  for (int i = 0; i < 8; i++) mv += analogReadMilliVolts(VBAT_ADC_PIN);
  return (mv / 8) / 1000.0f * VBAT_DIVIDER;
#else
  return -1;
#endif
}

#if DIAG_LIMIT_ENABLE
static bool speedLimitWanted = false;
static bool speedLimitActive = false;

// Emet une sequence de trames de diagnostic vers l'ECM (uniquement les trames
// capturees et placees dans diag_commands.h ; vide = n'emet rien).
static void sendDiagSequence(const DiagFrame *seq, size_t n) {
  for (size_t i = 0; i < n; i++) {
    twai_message_t m = {};
    m.identifier = seq[i].id;
    m.extd = seq[i].id > 0x7FF ? 1 : 0;
    m.data_length_code = seq[i].dlc;
    for (int b = 0; b < seq[i].dlc && b < 8; b++) m.data[b] = seq[i].data[b];
    twai_transmit(&m, pdMS_TO_TICKS(50));
    if (seq[i].gap_ms) delay(seq[i].gap_ms);
  }
}

static void applySpeedLimit(bool on) {
  if (on == speedLimitActive) return;
  if (on && DIAG_LIMIT_ON_COUNT) {
    sendDiagSequence(DIAG_LIMIT_ON, DIAG_LIMIT_ON_COUNT);
    speedLimitActive = true;
    Serial.println("Bridage ECM : ACTIVE");
  } else if (!on && DIAG_LIMIT_OFF_COUNT) {
    sendDiagSequence(DIAG_LIMIT_OFF, DIAG_LIMIT_OFF_COUNT);
    speedLimitActive = false;
    Serial.println("Bridage ECM : retire");
  }
}
#endif

// Mode voulu par le tableau de bord : s'il differe du mode courant, on le garde
// en memoire et on redemarre dedans.
static void applyModeFromServer(const char *m) {
  bool wantSniffer;
  if (strcmp(m, "sniffer") == 0) wantSniffer = true;
  else if (strcmp(m, "tracker") == 0) wantSniffer = false;
  else return;
  if (wantSniffer == snifferMode) return;
  prefs.putBool("sniffer", wantSniffer);
  Serial.printf("# Changement de mode demande : %s. Redemarrage...\n", wantSniffer ? "sniffer" : "suivi");
  Serial.flush();
  delay(500);
  ESP.restart();
}

// ---------- Zones interdites gardees dans le boitier ----------
// Le serveur envoie les zones interdites du compte ; le boitier les garde en memoire
// (NVS, conservee hors tension) et verifie lui-meme, chaque seconde moteur tournant,
// s'il est dans l'une d'elles : ca marche aussi sans 4G (le GPS n'a pas besoin du
// reseau). La limitation automatique de la vitesse viendra avec la commande de bridage
// du calculateur (DIAG_LIMIT_ENABLE, docs/08) : zoneLimitApply() est pret pour elle.
#define ZONE_MAX 16
#define ZONE_PTS_MAX 400
struct ZoneDef { int32_t id; uint8_t limitKmh; uint16_t first, n; float minLat, maxLat, minLon, maxLon; };
struct ZoneBlob { uint8_t count; uint16_t npts; ZoneDef z[ZONE_MAX]; float pts[ZONE_PTS_MAX][2]; };
static ZoneBlob zb;                 // zones en memoire vive (copie de la NVS)
static String zonesVer = "";        // version recue du serveur, renvoyee a chaque contact
static int curZone = -1;            // zone ou se trouve le jet-ski (-1 = aucune)
static uint32_t zoneOutMs = 0;      // debut de la sortie (on attend 10 s pour confirmer)

static bool inZone(const ZoneDef &z, float lat, float lon) {
  if (lat < z.minLat || lat > z.maxLat || lon < z.minLon || lon > z.maxLon) return false;
  bool in = false;
  for (int i = 0, j = z.n - 1; i < z.n; j = i++) {
    float yi = zb.pts[z.first + i][0], xi = zb.pts[z.first + i][1];
    float yj = zb.pts[z.first + j][0], xj = zb.pts[z.first + j][1];
    if (((yi > lat) != (yj > lat)) && (lon < (xj - xi) * (lat - yi) / (yj - yi) + xi)) in = !in;
  }
  return in;
}

// Entree / sortie de zone : c'est ici que le bridage s'appliquera.
static void zoneLimitApply(int idx) {
  if (idx >= 0)
    Serial.printf("# Zone interdite %ld : entree (vitesse limite %u km/h)\n", (long)zb.z[idx].id, zb.z[idx].limitKmh);
  else
    Serial.println("# Zone interdite : sortie");
#if DIAG_LIMIT_ENABLE
  applySpeedLimit(speedLimitWanted || (idx >= 0 && zb.z[idx].limitKmh > 0));
#endif
}

// Appelee a chaque position (1 Hz moteur tournant).
static void zoneCheck(float lat, float lon) {
  int found = -1;
  for (int i = 0; i < zb.count; i++) if (inZone(zb.z[i], lat, lon)) { found = i; break; }
  if (found >= 0) {
    zoneOutMs = 0;
    if (found != curZone) { curZone = found; zoneLimitApply(curZone); }
  } else if (curZone >= 0) {
    if (!zoneOutMs) zoneOutMs = millis();
    else if (millis() - zoneOutMs > 10000) { curZone = -1; zoneOutMs = 0; zoneLimitApply(-1); }
  }
}

// {"v":"ab12cd34","list":[{"id":3,"l":10,"p":[[41.59,9.28],...]}, ...]}
static bool applyZonesJson(JsonVariantConst zs) {
  JsonArrayConst list = zs["list"].as<JsonArrayConst>();
  if (list.isNull()) return false;
  static ZoneBlob next;
  memset(&next, 0, sizeof(next));
  for (JsonObjectConst o : list) {
    JsonArrayConst pts = o["p"].as<JsonArrayConst>();
    int n = pts.size();
    if (n < 3 || next.count >= ZONE_MAX || next.npts + n > ZONE_PTS_MAX) continue;
    ZoneDef &z = next.z[next.count];
    z.id = o["id"] | 0;
    z.limitKmh = o["l"] | 0;
    z.first = next.npts;
    z.n = n;
    z.minLat = z.minLon = 1e9f;
    z.maxLat = z.maxLon = -1e9f;
    for (JsonArrayConst pt : pts) {
      float la = pt[0] | 0.0f, lo = pt[1] | 0.0f;
      next.pts[next.npts][0] = la;
      next.pts[next.npts][1] = lo;
      next.npts++;
      z.minLat = min(z.minLat, la); z.maxLat = max(z.maxLat, la);
      z.minLon = min(z.minLon, lo); z.maxLon = max(z.maxLon, lo);
    }
    next.count++;
  }
  zb = next;
  curZone = -1;                     // re-evaluee a la prochaine position
  zoneOutMs = 0;
  prefs.putBytes("zones", &zb, sizeof(zb));
  return true;
}

static void loadZones() {
  memset(&zb, 0, sizeof(zb));
  zonesVer = prefs.getString("zonesv", "");
  if (prefs.getBytesLength("zones") == sizeof(zb)) prefs.getBytes("zones", &zb, sizeof(zb));
  else zonesVer = "";
  if (zb.count) Serial.printf("Zones interdites : %u en memoire (%u points)\n", zb.count, zb.npts);
}

// Reponse serveur : {"zones":{"v":...,"list":[...]}} quand la version a change.
static void applyZonesFromServer(JsonDocument &r) {
  if (!r["zones"].is<JsonObject>()) return;
  const char *v = r["zones"]["v"] | "";
  if (!*v || zonesVer == v) return;
  if (!applyZonesJson(r["zones"])) return;
  zonesVer = v;
  prefs.putString("zonesv", zonesVer);
  Serial.printf("# Zones interdites recues : %u (%u points), version %s\n", zb.count, zb.npts, v);
}

static void handleServerResponse(const String &response) {
  JsonDocument doc;
  DeserializationError jerr = deserializeJson(doc, response);
  if (response.isEmpty() || jerr) {
    // Reponse vide ou coupee : consignes, decodage et mise a jour seraient ignores.
    Serial.printf("# Reponse serveur illisible (%u octets, %s)\n", response.length(),
                  response.isEmpty() ? "vide" : jerr.c_str());
    return;
  }
  if (doc["start_inhibit"].is<bool>()) inhibitWanted = doc["start_inhibit"].as<bool>();
#if DIAG_LIMIT_ENABLE
  if (doc["speed_limit"].is<bool>()) {
    speedLimitWanted = doc["speed_limit"].as<bool>();
    applySpeedLimit(speedLimitWanted);
  }
#endif
#if COLLISION_ENABLE
  float cr = doc["collision_radius_m"] | 0.0f;
  if (cr >= 10 && cr <= 1000) collisionRadius = cr;
#endif
  {
    const char *sm = doc["sleep_mode"] | "";
    int want = strcmp(sm, "watch") == 0 ? SLEEP_WATCH : strcmp(sm, "deep") == 0 ? SLEEP_DEEP
             : strcmp(sm, "connected") == 0 ? SLEEP_CONNECTED : -1;
    if (want >= 0 && want != sleepMode) {
      sleepMode = want;
      prefs.putUChar("sleepm", sleepMode);
      Serial.printf("# Mode a l'arret : %s\n", sleepModeName(sleepMode));
    }
  }
  uint32_t a = doc["active_interval_s"] | 0;
  uint32_t p = doc["parked_interval_s"] | 0;
  if (a >= 5 && a <= 3600 && a != activeIntervalS) {
    activeIntervalS = a;
    prefs.putUInt("active_s", a);
  }
  if (p >= 60 && p <= 86400 && p != parkedIntervalS) {
    parkedIntervalS = p;
    prefs.putUInt("parked_s", p);
  }
  prefs.putBool("inhibit_w", inhibitWanted);
  applyInhibit();
  applySignalsFromServer(doc);
  applyZonesFromServer(doc);
  applyWatchFromServer(doc);
  handleOta(doc);
  applyModeFromServer(doc["mode"] | "");
}

// Acquiert un fix GNSS (waitFix : attendre, au reveil a froid) et met a jour
// l'etat anti-collision. Renvoie true si position valide.
static bool acquireFix(bool waitFix, float &lat, float &lon, float &speed, float &acc) {
  lat = lon = speed = acc = 0;
  float alt = 0;
  int vsat = 0, usat = 0;
  bool fix = false;
  uint32_t t0 = millis();
  do {
    fix = modem.getGPS(&lat, &lon, &speed, &alt, &vsat, &usat, &acc);
    speed *= KNOTS_TO_KMH;
    gpsSatsUsed = usat;
    gpsSatsView = vsat;
    if (fix || !waitFix) break;
    for (int i = 0; i < 20; i++) {                // 2 s entre deux essais, sans perdre de trames
      pollCan();
      delay(100);
    }
  } while (millis() - t0 < (uint32_t)GPS_FIX_TIMEOUT_S * 1000UL);
#if COLLISION_ENABLE
  if (fix) collisionSetOwn(lat, lon, speed / 3.6f);  // speed en km/h -> m/s
#endif
  return fix;
}

// Antenne 4G a laquelle le modem est relie (AT+CPSI?). Le serveur la traduit en
// position approximative (base publique d'antennes) quand le GPS ne capte pas.
// Le firmware du SIM7600 de ce boitier ne propose pas AT+CLBS (repond ERROR).
//   +CPSI: LTE,Online,208-20,0xE999,154393101,118,EUTRAN-BAND3,...
//   +CPSI: GSM,Online,208-20,0x1234,5678,...      (meme ordre pour WCDMA)
static bool readServingCell(String &radio, int &mcc, int &mnc, long &lac, long &cid) {
  modem.sendAT(GF("+CPSI?"));
  if (modem.waitResponse(3000, GF("+CPSI: ")) != 1) return false;
  String line = SerialAT.readStringUntil('\n');
  modem.waitResponse();
  line.trim();
  String f[5];
  int start = 0;
  for (int i = 0; i < 5; i++) {
    int comma = line.indexOf(',', start);
    if (comma < 0) { if (i < 4) return false; comma = line.length(); }
    f[i] = line.substring(start, comma);
    start = comma + 1;
  }
  if (f[0] == "LTE") radio = "lte";
  else if (f[0] == "WCDMA") radio = "wcdma";
  else if (f[0] == "GSM") radio = "gsm";
  else return false;                                  // NO SERVICE, etc.
  int dash = f[2].indexOf('-');
  if (dash < 0) return false;
  mcc = f[2].substring(0, dash).toInt();
  mnc = f[2].substring(dash + 1).toInt();
  lac = strtol(f[3].c_str(), nullptr, 16);            // 0xE999
  cid = f[4].toInt();
  return mcc > 0 && cid > 0;
}

static void addCellLocation(JsonDocument &doc, bool gpsFix) {
  if (gpsFix) return;
  String radio;
  int mcc = 0, mnc = 0;
  long lac = 0, cid = 0;
  if (!readServingCell(radio, mcc, mnc, lac, cid)) return;
  JsonObject c = doc["cell"].to<JsonObject>();
  c["radio"] = radio;
  c["mcc"] = mcc;
  c["mnc"] = mnc;
  c["lac"] = lac;
  c["cid"] = cid;
}

// ---------- Regime en direct ----------
// Moteur tournant, une tache releve le regime (et la vitesse lue sur le bus, si decodee)
// chaque seconde, meme pendant un envoi 4G. Les releves partent par paquets toutes les
// ~5 s (sendLive) et le panel les rejoue seconde par seconde.
#define LIVE_MAX 40
#define LIVE_SEND_MS 4000
static float liveRpm[LIVE_MAX], liveSpd[LIVE_MAX];
static uint32_t liveLastMs = 0;
static int liveN = 0;
static bool liveHasSpd = false;
static uint32_t lastLiveSendMs = 0;
static portMUX_TYPE liveMux = portMUX_INITIALIZER_UNLOCKED;

// Position chaque seconde moteur tournant (trace precis des balades). Lue dans la
// boucle principale (le modem n'accepte qu'une commande a la fois), envoyee avec les
// releves de regime. 4G coupee : on garde les 90 dernieres secondes.
#define GPS_MAX 90
struct GpsPt { uint32_t ms; float lat, lon, kmh, rpm; };
static GpsPt gpsBuf[GPS_MAX];
static int gpsN = 0;

static int signalIndex(const char *name) {
  for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++)
    if (strcmp(sigs[i].name, name) == 0 && sigs[i].id != 0) return i;
  return -1;
}

static void liveTask(void *) {
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(1000));
    pollCan();                                   // garde le bus a jour pendant les envois 4G
    if (!canAlive()) { wEngine = false; continue; }
    int ir = signalIndex("rpm"), is = signalIndex("speed_kmh");
    float rpm, spd;
    if (ir < 0) { wEngine = true; continue; }       // regime pas decode : bus actif = moteur
    if (!signalFresh(ir, rpm)) { wEngine = false; continue; }
    wEngine = rpm > 400;
    bool hasSpd = is >= 0 && signalFresh(is, spd);
    portENTER_CRITICAL(&liveMux);
    if (liveN == LIVE_MAX) {                     // plein (4G coupee) : on garde les plus recents
      memmove(liveRpm, liveRpm + 1, (LIVE_MAX - 1) * sizeof(float));
      memmove(liveSpd, liveSpd + 1, (LIVE_MAX - 1) * sizeof(float));
      liveN--;
    }
    liveRpm[liveN] = rpm;
    liveSpd[liveN] = hasSpd ? spd : -1;
    liveHasSpd = liveHasSpd || hasSpd;
    liveN++;
    liveLastMs = millis();
    portEXIT_CRITICAL(&liveMux);
  }
}

// Releve la position une fois par seconde (moteur tournant).
static void sampleGps() {
  static uint32_t last = 0;
  if (!modemReady || millis() - last < 1000) return;
  last = millis();
  float la, lo, sp;
  if (!modem.getGPS(&la, &lo, &sp)) return;
  gpsMissStreak = 0;
  sp *= KNOTS_TO_KMH;
#if COLLISION_ENABLE
  collisionSetOwn(la, lo, sp / 3.6f);
#endif
  float rpm = -1;
  int ir = signalIndex("rpm");
  if (ir >= 0 && !signalFresh(ir, rpm)) rpm = -1;
  if (gpsN == GPS_MAX) {
    memmove(gpsBuf, gpsBuf + 1, (GPS_MAX - 1) * sizeof(GpsPt));
    gpsN--;
  }
  gpsBuf[gpsN++] = {last, la, lo, sp, rpm};
  zoneCheck(la, lo);
}

// Ajoute les releves en attente au message (et vide les tampons).
static void addLive(JsonDocument &doc) {
  float r[LIVE_MAX], v[LIVE_MAX];
  int n;
  bool hs;
  uint32_t last;
  portENTER_CRITICAL(&liveMux);
  n = liveN;
  memcpy(r, liveRpm, n * sizeof(float));
  memcpy(v, liveSpd, n * sizeof(float));
  hs = liveHasSpd;
  last = liveLastMs;
  liveN = 0;
  liveHasSpd = false;
  portEXIT_CRITICAL(&liveMux);
  if (!n && !gpsN) return;
  JsonObject live = doc["live"].to<JsonObject>();
  if (n) {
    live["dt"] = 1000;
    live["age"] = millis() - last;
    JsonArray ar = live["rpm"].to<JsonArray>();
    for (int i = 0; i < n; i++) ar.add((int)lroundf(r[i]));
    if (hs) {
      JsonArray as = live["spd"].to<JsonArray>();
      for (int i = 0; i < n; i++) {
        if (v[i] < 0) as.add(nullptr);
        else as.add(serialized(String(v[i], 1)));
      }
    }
  }
  // Positions : [age en ms, lat, lon, km/h, tr/min ou null], de la plus ancienne a la plus recente.
  if (gpsN) {
    uint32_t now = millis();
    JsonArray ga = live["gps"].to<JsonArray>();
    for (int i = 0; i < gpsN; i++) {
      JsonArray pt = ga.add<JsonArray>();
      pt.add(now - gpsBuf[i].ms);
      pt.add(serialized(String(gpsBuf[i].lat, 6)));
      pt.add(serialized(String(gpsBuf[i].lon, 6)));
      pt.add(serialized(String(gpsBuf[i].kmh, 1)));
      if (gpsBuf[i].rpm < 0) pt.add(nullptr);
      else pt.add((int)lroundf(gpsBuf[i].rpm));
    }
    gpsN = 0;
  }
}

// Qualite du signal 4G (AT+CSQ, 0 a 31). Juste apres l'accroche au reseau, le modem
// repond 99 (« pas encore mesure ») : on lui laisse jusqu'a 3 s pour mesurer.
static int signalQuality() {
  int q = modem.getSignalQuality();
  for (int i = 0; i < 6 && q == 99; i++) {
    delay(500);
    q = modem.getSignalQuality();
  }
  return q;
}

// Etat du boitier ajoute a chaque envoi (tableau de bord : 4G, GPS, bus CAN).
static void addStatus(JsonDocument &doc) {
  doc["uptime_s"] = millis() / 1000;
  doc["fw"] = fwVersion();
  doc["fw_built"] = FW_BUILD + 13;
  doc["serial"] = devSerial;
  doc["claim_h"] = claimHash;   // permet au serveur d'enregistrer un boitier neuf
  if (otaError.length()) doc["ota_error"] = otaError;
  // Accu 18650 du boitier : c'est lui qui le fait vivre contact coupe. Avec l'USB ou le
  // jet-ski branche, la mesure inclut la tension de charge.
  doc["box_batt_v"] = serialized(String(boardVolts(BOARD_BAT_ADC), 2));
  // Raison du dernier demarrage, envoyee tant que le boitier tourne depuis moins de 10 min.
  if (millis() - wakeMs < 600000UL) doc["reset_reason"] = resetReasonText();
  doc["can_frames"] = canFrameCount;
  twai_status_info_t st;
  if (twai_get_status_info(&st) == ESP_OK) {
    doc["can_errors"] = st.bus_error_count;
    doc["can_missed"] = st.rx_missed_count;
  }
  if (gpsSatsUsed >= 0) doc["gps_sats"] = gpsSatsUsed;
  if (gpsSatsView >= 0) doc["gps_sats_view"] = gpsSatsView;
  String op = modem.getOperator();
  if (op.length()) doc["operator"] = op;
  // Valeurs decodees du bus (regime, heures moteur...), en suivi comme en sniffer.
  for (size_t i = 0; i < CAN_SIGNAL_COUNT; i++) {
    float v;
    if (sigs[i].id != 0 && signalFresh(i, v)) doc[sigs[i].name] = v;
  }
}

// Dernier point avant le sommeil : annonce toujours le jet-ski eteint. Sinon une trame
// isolee pendant l'extinction (le tableau de bord se coupe en plusieurs temps) faisait
// partir « contact mis » et le module restait affiche hors ligne au lieu d'en veille.
static bool reportParked = false;

// Construit le JSON d'un point (identique pour HTTPS et MQTT).
static void buildReportBody(String &body, bool fix, float lat, float lon, float speed, float acc) {
  JsonDocument doc;
  doc["device_id"] = devId;
  doc["key"] = devKey;
  doc["mode"] = "tracker";
  doc["fix"] = fix;
  if (fix) {
    doc["lat"] = serialized(String(lat, 6));
    doc["lon"] = serialized(String(lon, 6));
    doc["gps_speed_kmh"] = speed;
    doc["hdop"] = acc;
  }
  doc["can_alive"] = !reportParked && canAlive();
  doc["inhibit_active"] = inhibitActive;
  int csq = signalQuality();
  if (csq != 99) doc["rssi"] = csq;      // 99 = pas encore mesure : on n'envoie pas de faux signal
  doc["sig_ver"] = sigVer;
  doc["zones_v"] = zonesVer;
  addStatus(doc);
  addLive(doc);
  addWatch(doc);
  addCellLocation(doc, fix);
  float vbat = readBatteryVolts();
  if (vbat >= 0) doc["batt_v"] = vbat;
  serializeJson(doc, body);
}

#if TRANSPORT_MQTT
// Consigne recue du serveur/tableau de bord (meme format que la reponse HTTP).
static void mqttCallback(char *, byte *payload, unsigned int len) {
  String s;
  s.reserve(len);
  for (unsigned i = 0; i < len; i++) s += (char)payload[i];
  handleServerResponse(s);
}

static bool mqttEnsure() {
  if (!modemConnect()) return false;
  if (mqtt.connected()) return true;
  snprintf(telTopic, sizeof(telTopic), "seadoo/%s/telemetry", devId.c_str());
  snprintf(cmdTopic, sizeof(cmdTopic), "seadoo/%s/cmd", devId.c_str());
#if MQTT_USE_TLS
#ifdef MQTT_CA_CERT
  netClient.setCACert(MQTT_CA_CERT);   // verifie le certificat du broker
#else
  netClient.setInsecure();             // chiffre sans verifier le certificat (a eviter en production)
#endif
#endif
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(1024);
  mqtt.setKeepAlive(30);
  mqtt.setCallback(mqttCallback);
  String cid = String("seadoo-") + devId;
  if (!mqtt.connect(cid.c_str(), MQTT_USER, MQTT_PASS)) {
    Serial.printf("MQTT : echec connexion (etat %d)\n", mqtt.state());
    return false;
  }
  mqtt.subscribe(cmdTopic, 1);   // recoit la derniere consigne (message retenu par le broker)
  Serial.println("MQTT : connecte");
  return true;
}
#endif

// Envoie un point au serveur. waitFix : attendre un fix GNSS (reveil a froid).
// Envoi leger entre deux points complets : les releves de la seconde + les consignes.
static void sendLive() {
  lastLiveSendMs = millis();
  if (!modemConnect()) return;
  JsonDocument doc;
  doc["device_id"] = devId;
  doc["key"] = devKey;
  doc["mode"] = "tracker";
  doc["live_only"] = true;
  doc["fw"] = fwVersion();
  doc["sig_ver"] = sigVer;
  doc["zones_v"] = zonesVer;
  addLive(doc);
  addWatch(doc);
  if (doc["live"].isNull() && doc["can_ev"].isNull()) return;
  String body, response;
  serializeJson(doc, body);
  int status = 0;
  if (httpsPost(body, response, status) && status == 200) handleServerResponse(response);
}

static bool sendReport(bool waitFix) {
  if (!modemConnect()) return false;
  float lat, lon, speed, acc;
  bool fix = acquireFix(waitFix, lat, lon, speed, acc);
  lastFixOk = fix;
  String body;
  buildReportBody(body, fix, lat, lon, speed, acc);

#if TRANSPORT_MQTT
  if (!mqttEnsure()) return false;
  bool ok = mqtt.publish(telTopic, body.c_str());
  Serial.printf("Envoi MQTT : %s\n", ok ? "OK" : "ECHEC");
  return ok;
#else
  String response;
  int status = 0;
  bool ok = httpsPost(body, response, status) && status == 200;
  Serial.printf("Envoi : %s (HTTP %d)\n", ok ? "OK" : "ECHEC", status);
  if (ok) handleServerResponse(response);
  return ok;
#endif
}

// Intervalle entre points moteur tournant : ~1 s en MQTT, sinon le reglage serveur.
static uint32_t activeIntervalMs() {
#if TRANSPORT_MQTT
  return MQTT_PUBLISH_MS;
#else
  return activeIntervalS * 1000UL;
#endif
}

// Ligne CAN qui bouge (trames en cours) : plusieurs changements de niveau en ~60 ms.
// Une ligne bloquee au bas (transceiver sans courant) ne compte pas comme active.
static bool canLineActive() {
  pinMode(CAN_RX_PIN, INPUT);
  int prev = digitalRead(CAN_RX_PIN), edges = 0;
  uint32_t t0 = millis();
  while (millis() - t0 < 60 && edges < 4) {
    int v = digitalRead(CAN_RX_PIN);
    if (v != prev) { edges++; prev = v; }
  }
  return edges >= 2;
}

// Le jet-ski parle encore mais le controleur CAN du boitier n'entend plus rien (bus
// perturbe, outil branche sur la prise diag...) : on le relance au lieu de s'endormir.
// Avant, le boitier croyait le jet-ski eteint et dormait 30 min, contact mis.
static bool canRescue() {
  twai_stop();
  twai_driver_uninstall();
  if (!canLineActive()) return false;
  for (int attempt = 1; attempt <= 3; attempt++) {
    Serial.printf("# Bus CAN actif mais muet pour le boitier : relance du CAN (%d/3)\n", attempt);
    canFrameCount = 0;
    if (!canStart()) { delay(200); continue; }
    uint32_t t0 = millis();
    while (millis() - t0 < 1500) {
      pollCan();
      if (canFrameCount > 0) return true;
      delay(5);
    }
    twai_stop();
    twai_driver_uninstall();
    delay(300);
  }
  return false;
}

static void goToSleep() {
  // Jamais de sommeil tant que la ligne CAN montre des trames : on reprend l'ecoute.
  if (canRescue()) {
    Serial.println("# CAN relance : le jet-ski est toujours allume");
    return;
  }
  bool busTalking = canLineActive();     // encore active apres 3 relances : on reverifiera vite
  Serial.printf("Sommeil pour %lu s\n", (unsigned long)parkedIntervalS);
#if COLLISION_ENABLE && THROTTLE_LIMIT_ENABLE
  throttleRelease();                    // en veille : la telecommande garde le servo
#endif
#if TRANSPORT_MQTT
  if (mqtt.connected()) mqtt.disconnect();
#endif
#if COLLISION_ENABLE
  esp_now_deinit();
  WiFi.mode(WIFI_OFF);
#if BUZZER_PIN >= 0
  digitalWrite(BUZZER_PIN, LOW);
#endif
#endif
  twai_stop();
  twai_driver_uninstall();
#if RELAY_PIN >= 0
  gpio_hold_en((gpio_num_t)RELAY_PIN);            // le relais garde son etat pendant le sommeil
  gpio_deep_sleep_hold_en();
#endif
  digitalWrite(LED_PIN, HIGH);
  // Fausse alerte : reveil « moteur » sans aucune trame CAN. Le reveil par le moteur
  // reste coupe jusqu'a revoir le bus vivant (sinon reveil en boucle).
  if (canFrameCount > 0) wakeState.engineWakeOff = false;
  else if (wokeByEngine()) wakeState.engineWakeOff = true;
  // Ligne CAN encore active mais illisible : reveil dans 2 min pour reessayer, pas 30.
  esp_sleep_enable_timer_wakeup((uint64_t)(busTalking ? 120 : parkedIntervalS) * 1000000ULL);
#if WAKE_ON_CAN_RX
  // Veille legere en surveillant directement la ligne CAN (CRX, aucun fil en plus) :
  // au repos elle est au niveau haut ; la premiere trame du jet-ski qui demarre la passe
  // au bas et reveille le boitier en moins d'une seconde. Modem eteint : ~1 mA.
  // Ligne pas au repos (transceiver sans courant...) : sommeil profond classique.
  pinMode(CAN_RX_PIN, INPUT);
  bool rxIdle = true;
  for (int i = 0; i < 20 && rxIdle; i++) {
    rxIdle = digitalRead(CAN_RX_PIN) == HIGH;
    delay(2);
  }
  if (rxIdle && !wakeState.engineWakeOff && sleepMode != SLEEP_DEEP) {
    Serial.printf("# Veille legere (%s) : reveil a la premiere trame CAN ou a la minuterie\n", sleepModeName(sleepMode));
    Serial.flush();
    if (sleepMode == SLEEP_CONNECTED) {
      modemSleep();                      // Reactif : modem en veille connectee
    } else if (modemReady) {
      modem.poweroff();                  // Stockage : modem eteint, il redemarrera au besoin
      modemReady = false;
    }
    gpio_wakeup_enable((gpio_num_t)CAN_RX_PIN, GPIO_INTR_LOW_LEVEL);
    esp_sleep_enable_gpio_wakeup();
    esp_light_sleep_start();
    bool engine = esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_GPIO;
    gpio_wakeup_disable((gpio_num_t)CAN_RX_PIN);
    esp_sleep_disable_wakeup_source(ESP_SLEEP_WAKEUP_ALL);
    // Reprise sur place (pas de redemarrage) : le modem est toujours connecte.
    inPlaceWake = true;
    bootLightWake = engine ? LIGHT_ENGINE : LIGHT_TIMER;
    wakeMs = millis();
    Serial.printf("# Reveil (%s)\n", engine ? "moteur" : "minuterie");
    canFrameCount = 0;
    lastCanMs = 0;
    if (!canStart()) Serial.println("Echec demarrage CAN");
#if COLLISION_ENABLE
    collisionInit();
#endif
    modemWake();
    uint32_t t0 = millis();
    while (millis() - t0 < 1500) {       // 1,5 s pour entendre le bus : moteur tournant ?
      pollCan();
      delay(5);
    }
    reportedOnce = false;                // envoi immediat (sans attendre le GPS si moteur)
    return;
  }
  if (modemReady) modem.poweroff();      // sommeil profond : modem eteint
  Serial.printf("# Sommeil profond (%s)\n", sleepMode == SLEEP_DEEP ? "hibernation" : wakeState.engineWakeOff ? "fausse alerte au dernier reveil" : "ligne CAN pas au repos");
#endif
#if WAKE_PIN >= 0
  // Au repos, CRX reste au niveau haut ; des la premiere trame (moteur demarre)
  // il passe au bas et reveille le boitier. Les broches 34-39 sont en entree
  // seule et pilotees par le transceiver : pas de pull interne a regler.
  // Sans le fil CRX -> WAKE_PIN, ou si la broche est deja basse, elle reveillerait le
  // boitier aussitot, en boucle (un contact toutes les 2 min au lieu de 30) : on
  // n'arme ce reveil que si la broche est vraiment au repos, et plus du tout apres un
  // reveil « moteur » sans aucune trame CAN (fausse alerte), jusqu'a revoir le bus.
  bool pinIdle = true;
  for (int i = 0; i < 20 && pinIdle; i++) {
    pinIdle = digitalRead(WAKE_PIN) == HIGH;
    delay(2);
  }
  if (pinIdle && !wakeState.engineWakeOff) esp_sleep_enable_ext1_wakeup(1ULL << WAKE_PIN, ESP_EXT1_WAKEUP_ALL_LOW);
  else Serial.printf("# Reveil par le moteur desactive pour ce sommeil (%s)\n",
                     wakeState.engineWakeOff ? "fausse alerte au dernier reveil" : "broche de reveil au niveau bas");
#endif
  esp_deep_sleep_start();
}

// ---------- Mode sniffer : tache reseau (GPS + signe de vie) ----------
static volatile bool snifFix = false;
static volatile float snifLat = 0, snifLon = 0;

static uint32_t heartbeatS = SNIFFER_HEARTBEAT_S;   // 5 s pendant l'assistant de decodage

// Envoie le resume de l'etape terminee. Format compact, un tableau par identifiant :
//   [id, trames, dlc, [min x8], [max x8], [moyenne x8], [moy. 16 bits BE x7], [LE x7]]
static bool sendCaptureResult(const String &step) {
  static CapId snap[CAP_MAX_IDS];
  portENTER_CRITICAL(&capMux);
  int n = capCount;
  memcpy(snap, capIds, sizeof(CapId) * n);
  uint32_t frames = capFrames, overflow = capOverflow, dur = millis() - capStartMs;
  portEXIT_CRITICAL(&capMux);

  String body;
  body.reserve(512 + n * 260);
  body += "{\"device_id\":\"" + devId + "\",\"key\":\"" + devKey + "\",\"mode\":\"sniffer\",\"capture_result\":{\"step\":\"";
  body += step;
  body += "\",\"dur_ms\":" + String(dur) + ",\"frames\":" + String(frames) + ",\"overflow\":" + String(overflow) + ",\"ids\":[";
  for (int i = 0; i < n; i++) {
    const CapId &c = snap[i];
    if (i) body += ',';
    body += '[' + String(c.id) + ',' + String(c.n) + ',' + String(c.dlc) + ",[";
    for (int b = 0; b < 8; b++) { if (b) body += ','; body += String(b < c.dlc ? c.mn[b] : 0); }
    body += "],[";
    for (int b = 0; b < 8; b++) { if (b) body += ','; body += String(b < c.dlc ? c.mx[b] : 0); }
    body += "],[";
    for (int b = 0; b < 8; b++) { if (b) body += ','; body += String(c.n && b < c.dlc ? (double)c.sum[b] / c.n : 0.0, 2); }
    body += "],[";
    for (int b = 0; b < 7; b++) { if (b) body += ','; body += String(c.n && b + 1 < c.dlc ? (double)c.sbe[b] / c.n : 0.0, 1); }
    body += "],[";
    for (int b = 0; b < 7; b++) { if (b) body += ','; body += String(c.n && b + 1 < c.dlc ? (double)c.sle[b] / c.n : 0.0, 1); }
    body += "]]";
  }
  body += "]}}";
  String response;
  int status = 0;
  bool ok = httpsPost(body, response, status) && status == 200;
  Serial.printf("# Resume de l'etape envoye : %s (HTTP %d, %d identifiants, %lu trames, %u octets)\n",
                ok ? "OK" : "ECHEC", status, n, (unsigned long)frames, body.length());
  return ok;
}

// Consigne de capture dans la reponse serveur : {"capture":{"step":"<uuid>","rec":true|false}}
// Envoie la balade : pour chaque point, le temps, la vitesse GPS et les octets qui ont
// bouge pendant la balade (les octets fixes sont envoyes une seule fois).
//   series: { ids:[[id,dlc]...], t:[ms...], v:[km/h ou -1...],
//             cols:[[index_id,octet]...], konst:[[index_id,octet,valeur]...], d:"hex" }
static bool sendSeriesResult(const String &step) {
  const int n = serN, nc = serCols;
  if (!serBuf || n == 0) return sendCaptureResult(step);
  // Colonnes qui varient.
  static int16_t colI[SER_MAX_IDS * 8];
  static uint8_t colB[SER_MAX_IDS * 8];
  int ncol = 0;
  String konst;
  for (int i = 0; i < nc; i++) {
    for (int b = 0; b < serIds[i].dlc; b++) {
      uint8_t mn = 255, mx = 0;
      for (int k = 0; k < n; k++) {
        uint8_t v = serBuf[((size_t)k * nc + i) * 8 + b];
        if (v < mn) mn = v;
        if (v > mx) mx = v;
      }
      if (mn != mx) { colI[ncol] = i; colB[ncol] = b; ncol++; }
      else { if (konst.length()) konst += ','; konst += '[' + String(i) + ',' + String(b) + ',' + String(mn) + ']'; }
    }
  }
  String body;
  body.reserve(800 + n * (ncol * 2 + 14) + konst.length());
  body += "{\"device_id\":\"" + devId + "\",\"key\":\"" + devKey + "\",\"mode\":\"sniffer\",\"capture_result\":{\"step\":\"";
  body += step;
  body += "\",\"dur_ms\":" + String(millis() - serStartMs) + ",\"frames\":" + String(n) + ",\"series\":{\"ids\":[";
  for (int i = 0; i < nc; i++) { if (i) body += ','; body += '[' + String(serIds[i].id) + ',' + String(serIds[i].dlc) + ']'; }
  body += "],\"t\":[";
  for (int k = 0; k < n; k++) { if (k) body += ','; body += String(serTime[k]); }
  body += "],\"v\":[";
  for (int k = 0; k < n; k++) { if (k) body += ','; body += serSpeed[k] < 0 ? String("-1") : String(serSpeed[k], 1); }
  body += "],\"cols\":[";
  for (int c = 0; c < ncol; c++) { if (c) body += ','; body += '[' + String(colI[c]) + ',' + String(colB[c]) + ']'; }
  body += "],\"konst\":[" + konst + "],\"d\":\"";
  static const char HEX_[] = "0123456789ABCDEF";
  for (int k = 0; k < n; k++) {
    for (int c = 0; c < ncol; c++) {
      uint8_t v = serBuf[((size_t)k * nc + colI[c]) * 8 + colB[c]];
      body += HEX_[v >> 4];
      body += HEX_[v & 15];
    }
  }
  body += "\"}}}";
  String response;
  int status = 0;
  bool ok = httpsPost(body, response, status) && status == 200;
  Serial.printf("# Balade envoyee : %s (HTTP %d, %d points, %d colonnes variables, %u octets)\n",
                ok ? "OK" : "ECHEC", status, n, ncol, body.length());
  return ok;
}

static void handleCapture(JsonDocument &r) {
  uint32_t poll = r["poll_s"] | 0;
  if (poll >= 3 && poll <= 600) heartbeatS = poll;
  const char *step = r["capture"]["step"] | "";
  bool rec = r["capture"]["rec"] | false;
  bool series = r["capture"]["series"] | false;
  if (step[0] && rec && capStep != step) {
    capReset();
    capStep = step;
    capRecording = true;
    if (series) serStart(); else serStop();
    Serial.printf("# Capture : debut de l'etape %s%s\n", step, series ? " (balade libre)" : "");
  } else if (step[0] && !rec && capStep == step) {
    capRecording = false;
    bool wasSeries = serActive || serBuf != nullptr;
    serActive = false;                 // plus de nouveaux points pendant l'envoi
    Serial.printf("# Capture : fin de l'etape %s, envoi\n", step);
    bool ok = wasSeries ? sendSeriesResult(capStep) : sendCaptureResult(capStep);
    if (ok) { capStep = ""; serStop(); }   // sinon : nouvel essai au prochain contact
  } else if (!step[0] && (capRecording || serActive || serBuf)) {
    capRecording = false;              // etape annulee depuis le tableau de bord
    serStop();
    capStep = "";
  }
}

static void snifferHeartbeat() {
  if (!modemConnect()) return;
  JsonDocument doc;
  doc["device_id"] = devId;
  doc["key"] = devKey;
  doc["mode"] = "sniffer";
  doc["fix"] = (bool)snifFix;
  if (snifFix) {
    doc["lat"] = serialized(String((float)snifLat, 6));
    doc["lon"] = serialized(String((float)snifLon, 6));
  }
  doc["can_alive"] = canAlive();
  int csq = signalQuality();
  if (csq != 99) doc["rssi"] = csq;      // 99 = pas encore mesure : on n'envoie pas de faux signal
  doc["sig_ver"] = sigVer;
  doc["zones_v"] = zonesVer;
  if (capStep.length()) {
    doc["capture"]["step"] = capStep;
    // Balade libre : nombre de points GPS ; sinon nombre de trames.
    doc["capture"]["frames"] = (serActive || serBuf) ? (uint32_t)serN : (uint32_t)capFrames;
    doc["capture"]["ids"] = (int)capCount;
  }
  addStatus(doc);
  addCellLocation(doc, snifFix);
  String body, response;
  serializeJson(doc, body);
  int status = 0;
  bool ok = httpsPost(body, response, status) && status == 200;
  Serial.printf("# Signe de vie serveur : %s (HTTP %d)\n", ok ? "OK" : "ECHEC", status);
  if (!ok) return;
  JsonDocument r;
  if (deserializeJson(r, response)) return;
  applySignalsFromServer(r);
  applyZonesFromServer(r);
  handleCapture(r);
  handleOta(r);
  applyModeFromServer(r["mode"] | "");
}

static void snifferNetTask(void *) {
  modemPowerOn();
  uint32_t t0 = millis(), lastGps = 0, lastBeat = 0;
  int gpsState = 0;   // 0 = attente modem, 1 = recherche, 2 = position, 3 = modem muet
  for (;;) {
    uint32_t now = millis();
    if (now - lastGps > (serActive ? 1000u : 2000u)) {
      lastGps = now;
      if (serActive && gpsState != 2 && gpsState != 1) serSample(-1);
      if (gpsState == 0 || gpsState == 3) {
        if (modem.testAT(300)) {
          modem.init();
          modem.enableGPS();
          modemReady = true;
          gpsState = 1;
          Serial.println("# GPS : modem pret, recherche des satellites");
        } else if (now - t0 > 45000) {
          gpsState = 3;
        }
#if SNIFFER_WEB
        snifweb::setGps(gpsState, false, 0, 0, 0, 0, 0, 0, 0);
#endif
      } else {
        float la = 0, lo = 0, sp = 0, al = 0, ac = 0;
        int vs = 0, us = 0;
        bool fix = modem.getGPS(&la, &lo, &sp, &al, &vs, &us, &ac);
        sp *= KNOTS_TO_KMH;
        gpsState = fix ? 2 : 1;
        gpsSatsUsed = us;
        gpsSatsView = vs;
        if (fix) { snifLat = la; snifLon = lo; }
        snifFix = fix;
        serSample(fix ? sp : -1);
#if SNIFFER_WEB
        snifweb::setGps(gpsState, fix, la, lo, sp, al, vs, us, ac);
#endif
      }
    }
    // Pendant une balade, un envoi HTTPS bloque la tache 2-4 s : on espace les signes de vie.
    uint32_t beatS = serActive && heartbeatS < 10 ? 10 : heartbeatS;
    if (modemReady && (lastBeat == 0 || now - lastBeat > beatS * 1000UL)) {
      lastBeat = now;
      snifferHeartbeat();
    }
    vTaskDelay(pdMS_TO_TICKS(100));
  }
}

static void startSnifferNetTask() {
  // Coeur 0 : la boucle CAN/SD/web reste seule sur le coeur 1.
  xTaskCreatePinnedToCore(snifferNetTask, "snifnet", 12288, nullptr, 1, nullptr, 0);
}

// ---------- Identite ----------
static String randomText(const char *alphabet, int n) {
  String out;
  int m = strlen(alphabet);
  for (int i = 0; i < n; i++) out += alphabet[esp_random() % m];
  return out;
}

static String sha256Hex(const String &text) {
  uint8_t h[32];
  mbedtls_sha256_ret((const unsigned char *)text.c_str(), text.length(), h, 0);
  char hex[65];
  for (int i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", h[i]);
  return String(hex);
}

static void loadIdentity() {
  uint8_t mac[6];
  esp_efuse_mac_get_default(mac);
  char s[16];
  snprintf(s, sizeof(s), "NX-%02X%02X%02X%02X", mac[2], mac[3], mac[4], mac[5]);
  devSerial = s;
  devId = prefs.getString("dev_id", "");
  devKey = prefs.getString("dev_key", "");
#if defined(DEVICE_ID) && defined(DEVICE_KEY) && !NAUTIX_PRODUCTION
  if (!devId.length()) {               // boitier deja en service : on garde son identite
    devId = DEVICE_ID;
    devKey = DEVICE_KEY;
    prefs.putString("dev_id", devId);
    prefs.putString("dev_key", devKey);
  }
#endif
  if (!devId.length() || devKey.length() < 32) {   // boitier neuf
    devId = devSerial;
    devKey = randomText("0123456789abcdef", 48);
    prefs.putString("dev_id", devId);
    prefs.putString("dev_key", devKey);
    Serial.println("# Identite creee pour ce boitier");
  }
  claimCode = prefs.getString("claim", "");
  if (claimCode.length() != 8) {
    // Sans caracteres ambigus (0/O, 1/I/L) : il est recopie a la main depuis l'etiquette.
    claimCode = randomText("ABCDEFGHJKMNPQRSTUVWXYZ23456789", 8);
    prefs.putString("claim", claimCode);
  }
  claimHash = sha256Hex(claimCode);
}

// ---------- Mode atelier ----------
// L'outil d'atelier (tools/atelier.py) envoie "ATELIER" juste apres un redemarrage :
// le boitier reste alors eveille et repond aux commandes TEST, ID et REBOOT. Chaque
// verification est envoyee sur une ligne "#T {json}" ; la fin du test par "#FIN".
static bool workshopRequested() {
  String l;
  uint32_t t0 = millis();
  while (millis() - t0 < 1200) {
    while (Serial.available()) {
      char c = Serial.read();
      if (c == '\n' || c == '\r') {
        if (l.indexOf("ATELIER") >= 0) return true;
        l = "";
      } else if (l.length() < 32) {
        l += c;
      }
    }
    delay(5);
  }
  return false;
}

static void wsCheck(const char *step, const char *state, const String &detail) {
  JsonDocument d;
  d["step"] = step;
  d["state"] = state;      // run | ok | warn | fail | skip
  d["detail"] = detail;
  Serial.print("#T ");
  serializeJson(d, Serial);
  Serial.println();
}

static void wsIdentity() {
  JsonDocument d;
  d["serial"] = devSerial;
  d["code"] = claimCode.substring(0, 4) + "-" + claimCode.substring(4);
  d["fw"] = fwVersion();
  d["id"] = devId;
  d["mark"] = FW_MARK;
  d["legacy"] = devId != devSerial;   // identite reprise d'un ancien boitier
  Serial.print("#ATELIER ");
  serializeJson(d, Serial);
  Serial.println();
}

static void wsSkip(const char *const *steps, int n, const char *why) {
  for (int i = 0; i < n; i++) wsCheck(steps[i], "skip", why);
}

static void workshopTest() {
  // 1. Accu du boitier (le fait vivre contact coupe)
  float vb = boardVolts(BOARD_BAT_ADC);
  String vs = String(vb, 2) + " V";
  if (vb < 1) {
    // Rien sur IO35 : accu absent, interrupteur de l'accu coupe, ou mesure sur une autre broche.
    String other = " (io34 " + String(boardVolts(34), 2) + " · io36 " + String(boardVolts(36), 2) +
                   " · io39 " + String(boardVolts(39), 2) + " V)";
    wsCheck("accu", "fail", vs + " : rien mesuré. Accu en place ? interrupteur de l'accu sur ON ?" + other);
  }
  else if (vb < 3.3) wsCheck("accu", "fail", vs + " : à recharger avant livraison");
  else if (vb < 3.6) wsCheck("accu", "warn", vs + " : un peu faible, laisser charger");
  else wsCheck("accu", "ok", vs);

  // 2. Modem 4G
  wsCheck("modem", "run", "Démarrage du modem (15 s)");
  if (!modemReady) modemPowerOn();
  bool up = false;
  for (int i = 0; i < 30 && !up; i++) up = modem.testAT(1000);
  if (!up || !modem.init()) {
    wsCheck("modem", "fail", "Le modem 4G ne répond pas");
    static const char *const rest[] = {"sim", "reseau", "data", "serveur", "gps"};
    wsSkip(rest, 5, "Modem hors service");
  } else {
    modemReady = true;
    wsCheck("modem", "ok", "IMEI " + modem.getIMEI());

    // 3. Carte SIM
    SimStatus ss = modem.getSimStatus();
    bool simOk = ss == SIM_READY;
    if (!simOk) {
      wsCheck("sim", "fail", ss == SIM_LOCKED ? "Code PIN actif : le retirer (téléphone)" : "Carte SIM absente ou mal insérée");
      static const char *const rest[] = {"reseau", "data", "serveur"};
      wsSkip(rest, 3, "Pas de carte SIM");
    } else {
      wsCheck("sim", "ok", "ICCID " + modem.getSimCCID());

      // 4. Reseau 4G
      wsCheck("reseau", "run", "Recherche du réseau (jusqu'à 90 s)");
      bool net = modem.isNetworkConnected() || modem.waitForNetwork(90000L);
      int csq = modem.getSignalQuality();
      String sig = csq == 99 ? String("signal inconnu") : "signal " + String(csq) + "/31";
      if (!net) {
        wsCheck("reseau", "fail", "Pas de réseau (" + sig + ") : antenne 4G branchée ?");
        static const char *const rest[] = {"data", "serveur"};
        wsSkip(rest, 2, "Pas de réseau");
      } else {
        wsCheck("reseau", csq >= 10 && csq != 99 ? "ok" : "warn",
                modem.getOperator() + " · " + sig + (csq < 10 || csq == 99 ? " (faible)" : ""));

        // 5. Connexion data (APN)
        wsCheck("data", "run", "Connexion internet");
        if (!modem.isGprsConnected() && !modem.gprsConnect(APN, APN_USER, APN_PASS)) {
          wsCheck("data", "fail", String("Connexion refusée : vérifier l'APN (") + APN + ")");
          wsCheck("serveur", "skip", "Pas d'internet");
        } else {
          wsCheck("data", "ok", String("APN ") + APN);

          // 6. Serveur : ce premier contact enregistre le boitier (sans proprietaire)
          wsCheck("serveur", "run", "Envoi au serveur");
          String body, resp;
          int st = 0;
          buildReportBody(body, false, 0, 0, 0, 0);
          bool ok = httpsPost(body, resp, st) && st == 200;
          if (ok) wsCheck("serveur", "ok", "Boîtier enregistré, prêt à être ajouté à un compte");
          else if (st == 409) wsCheck("serveur", "fail", "Ce boîtier est encore relié à un compte client : le retirer du compte dans l'app, puis relancer les vérifications");
          else if (st == 401) wsCheck("serveur", "fail", "Clé refusée : ce numéro existe déjà sur le serveur avec une autre clé");
          else wsCheck("serveur", "fail", st ? "Réponse du serveur : " + String(st) : String("Serveur injoignable"));
        }
      }
    }

    // 7. GPS (independant de la carte SIM)
    modem.enableGPS();
    float lat = 0, lon = 0, speed = 0, alt = 0, acc = 0;
    int vsat = 0, usat = 0;
    bool fix = false;
    uint32_t t0 = millis(), lastNote = 0;
    while (!fix && millis() - t0 < 60000) {
      fix = modem.getGPS(&lat, &lon, &speed, &alt, &vsat, &usat, &acc);
      if (!fix && millis() - lastNote > 5000) {
        lastNote = millis();
        wsCheck("gps", "run", "Recherche des satellites : " + String((millis() - t0) / 1000) + " s / 60");
      }
      if (!fix) delay(2000);
    }
    if (fix) wsCheck("gps", "ok", "Position trouvée, " + String(usat) + " satellites");
    else if (vsat > 0) wsCheck("gps", "warn", String(vsat) + " satellites vus, pas encore de position : approcher d'une fenêtre");
    else wsCheck("gps", "warn", "Aucun satellite : normal en intérieur, vérifier l'antenne GPS");
  }

  // 8. Bus CAN
  twai_status_info_t cs;
  if (twai_get_status_info(&cs) != ESP_OK || cs.state != TWAI_STATE_RUNNING) {
    wsCheck("can", "fail", "Contrôleur CAN arrêté");
  } else if (canFrameCount > 0) {
    wsCheck("can", "ok", String((unsigned long)canFrameCount) + " trames reçues");
  } else {
    wsCheck("can", "warn", "Contrôleur prêt, aucun bus branché (normal à l'atelier)");
  }
  Serial.println("#FIN");
}

static void workshopLoop() {
  Serial.println("# Mode atelier : le boitier reste eveille (TEST, ID, REBOOT)");
  wsIdentity();
  String l;
  uint32_t lastCmd = millis();
  for (;;) {
    // Oublie a l'atelier : reprise du fonctionnement normal apres 3 min sans commande.
    if (millis() - lastCmd > 180000UL) {
      Serial.println("# Mode atelier : 3 min sans commande, redemarrage normal");
      Serial.flush();
      ESP.restart();
    }
    pollCan();
    while (Serial.available()) {
      char c = Serial.read();
      if (c == '\n' || c == '\r') {
        l.trim();
        if (l.length()) lastCmd = millis();
        if (l == "TEST") { workshopTest(); lastCmd = millis(); }
        else if (l == "ID" || l == "ATELIER") wsIdentity();
        else if (l == "REBOOT") ESP.restart();
        l = "";
      } else if (l.length() < 32) {
        l += c;
      }
    }
    delay(5);
  }
}

// ---------- Programme principal ----------
void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  delay(200);
  wakeStateInit();
  prefs.begin("seadoo", false);
  loadIdentity();
  Serial.printf("\nBoitier NautiX [%s] - profil par defaut : %s\n", devId.c_str(), PROFILE_NAME);
  Serial.printf("Numero de serie : %s | Code d'appairage : %s-%s\n", devSerial.c_str(),
                claimCode.substring(0, 4).c_str(), claimCode.substring(4).c_str());
  Serial.printf("Logiciel : version %s (%s, compile le %s)\n", fwVersion(), FW_MARK, FW_BUILD + 13);
  inhibitWanted = prefs.getBool("inhibit_w", false);
  activeIntervalS = prefs.getUInt("active_s", ACTIVE_INTERVAL_S);
  parkedIntervalS = prefs.getUInt("parked_s", PARKED_INTERVAL_S);
  sleepMode = prefs.getUChar("sleepm", SLEEP_CONNECTED);
  if (sleepMode > SLEEP_DEEP) sleepMode = SLEEP_CONNECTED;
  relayWrite(prefs.getBool("inhibit", false));
  loadSignals();
  loadZones();
  loadWatch();
  snifferMode = prefs.getBool("sniffer", SNIFFER_MODE);
  Serial.printf("Mode : %s\n", snifferMode ? "sniffer" : "suivi");
  Serial.printf("Demarrage : %s | accu du boitier %.2f V\n", resetReasonText(), boardVolts(BOARD_BAT_ADC));

  if (!canStart()) Serial.println("Echec demarrage CAN");
  if (workshopRequested()) workshopLoop();   // outil d'atelier : ne revient jamais

  if (snifferMode) snifferLoop();   // ne revient jamais
  xTaskCreatePinnedToCore(liveTask, "live", 4096, nullptr, 1, nullptr, 0);   // regime chaque seconde

#if COLLISION_ENABLE
  collisionInit();
#if COLLISION_LOG
  collisionLogInit();
#endif
#if THROTTLE_LIMIT_ENABLE
  throttleInit();
#endif
#endif

  // Laisse 3 s au bus pour se manifester avant de decider si le jet-ski est allume.
  uint32_t t0 = millis();
  while (millis() - t0 < 3000) {
    pollCan();
    delay(5);
  }
}

void loop() {
  pollCan();
  watchTick();
  applyInhibit();

  bool alive = canAlive();
  uint32_t now = millis();
  // Economie d'accu : processeur a 80 MHz quand le jet-ski est arrete (le boitier vit sur
  // son accu), pleine vitesse quand il tourne (alimente par le jet-ski).
  static int cpuMhz = 0;
  int wantMhz = alive ? 240 : 80;
  if (wantMhz != cpuMhz) { setCpuFrequencyMhz(wantMhz); cpuMhz = wantMhz; }

#if TRANSPORT_MQTT
  if (modemReady && mqtt.connected()) mqtt.loop();   // traite les consignes entrantes
#endif

  if (alive) sampleGps();                       // position chaque seconde (trace + anti-collision)
#if COLLISION_ENABLE
  if (alive) collisionTick();
#endif

  if (!reportedOnce || (alive && now - lastReportMs >= activeIntervalMs())) {
    // Premier envoi tout de suite, sans attendre le GPS : etat, accu, antenne 4G.
    // Moteur arrete et pas encore de fix : on reste eveille pour envoyer la position.
    bool first = !reportedOnce;
    sendReport(false);
    if (first && !alive && !lastFixOk) {
      fixPending = true;
      fixWaitStart = millis();
      // Reveil de la minuterie (jet-ski gare) : le GPS a ete coupe moins d'une heure, il
      // retrouve sa position en quelques secondes s'il voit le ciel. On n'attend donc que
      // 25 s, et 6 s seulement apres deux echecs d'affilee (jet-ski sous abri) : c'etait
      // la plus grosse depense de l'accu a l'arret. Mise sous tension : 90 s comme avant.
      fixWaitTimer = inPlaceWake ? bootLightWake == LIGHT_TIMER
                                 : esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_TIMER;
      fixWaitMaxMs = !fixWaitTimer ? (uint32_t)GPS_FIX_TIMEOUT_S * 1000UL
                   : gpsMissStreak >= 2 ? 6000UL : 25000UL;
    }
    reportedOnce = true;
    lastReportMs = millis();
    lastLiveSendMs = lastReportMs;
    return;
  }
  // Moteur tournant : regime en direct toutes les ~5 s entre deux points complets.
  if (alive && now - lastLiveSendMs >= LIVE_SEND_MS) {
    sendLive();
    return;
  }

  if (!alive && fixPending) {
    // En attente du GPS (2 s entre deux essais) : la position part des qu'il capte.
    static uint32_t lastTry = 0;
    if (now - fixWaitStart > fixWaitMaxMs) {
      fixPending = false;
      if (fixWaitTimer && gpsMissStreak < 255) gpsMissStreak++;
      Serial.printf("# Pas de fix GPS en %lu s : position approchee par la 4G seulement\n",
                    (unsigned long)(fixWaitMaxMs / 1000));
    } else if (now - lastTry > 2000) {
      lastTry = now;
      float la, lo;
      if (modemReady && modem.getGPS(&la, &lo)) {
        sendReport(false);
        fixPending = false;
        gpsMissStreak = 0;
        Serial.printf("# Position envoyee (fix en %lu s)\n", (unsigned long)((millis() - fixWaitStart) / 1000));
      }
    }
    delay(2);
    return;
  }
  if (!alive) {
    // Jet-ski eteint et position envoyee : un dernier point puis sommeil profond.
    if (lastCanMs != 0) {                         // il vient de s'eteindre
      reportParked = true;
      sendReport(false);
      reportParked = false;
    }
    goToSleep();
  }
  delay(2);
}
