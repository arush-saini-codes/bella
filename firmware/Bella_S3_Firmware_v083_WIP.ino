/*
 *  Bella Handheld Firmware v0.8.3
 *  ================================
 *  ESP32-S3-DevKitC-1 v1.1 + ILI9341 2.4" TFT LCD Shield
 *
 *  HOTFIX v0.8.3 (reverted WiFi task/mutex architecture):
 *  - Reverted to synchronous WiFi connect/reconnect (no separate task, no
 *    mutex) after the task+mutex approach introduced a worse connectivity
 *    regression; WiFi logic now matches the proven pre-v0.8 pattern.
 *
 *  HOTFIX v0.8.2 (heartbeat/network reliability):
 *  - Root cause of "Heartbeat -> Funnel code=-1 FAILED" repeating: three
 *    background tasks (wifiConnect, heartbeat, noteUpload) could all try to
 *    open HTTPS/TLS connections at the same time. ESP32's WiFiClientSecure/
 *    TLS layer isn't safe for concurrent use across tasks — two simultaneous
 *    secure connections corrupt shared internal state and fail silently,
 *    regardless of which CPU core each task runs on (the radio and TLS
 *    engine are single shared resources, not per-core). Added a global
 *    mutex (NetLock) so only one network call happens at a time, system-wide
 *    — applied to all 3 background tasks plus every screen's fetch/action
 *    function. Heartbeat and UI-triggered fetches use a bounded wait (skip
 *    or show "network busy" rather than freezing if something else is mid
 *    -transfer); the WiFi-connect task and note-upload task wait as long as
 *    needed since they're background work on Core 0, not user-facing.
 *
 *  HOTFIX v0.8.1 (touch freeze + battery reading):
 *  - Root cause of "touch unusable until NTP synced": v0.8.0 ran WiFi connect,
 *    WiFi-credential sync, and wallpaper download as BLOCKING calls directly
 *    in the main loop, freezing touch/buttons for up to ~30-50s. Moved ALL of
 *    this to a dedicated background task on Core 0 (wifiConnectTask) — the
 *    main loop (Core 1, touch/buttons/drawing) never blocks on network calls
 *    again, no matter how long a connection attempt takes.
 *  - Battery reading now averages 12 ADC samples (discarding the first two)
 *    with settling delays between them — the real circuit has a 100K
 *    resistor in series between the divider tap and GPIO4 for protection,
 *    and that much source impedance needs settling time the ESP32 ADC's
 *    sample-and-hold cap wasn't getting with a single fast read. Added a
 *    throttled Serial debug line printing the raw averaged mV/voltage.
 *
 *  New in v0.8.0:
 *  - Faster NTP sync: configTime fired immediately on WiFi connect
 *  - Real battery ADC reading on GPIO 4, status bar + Device Info
 *  - Note detail view now scrollable (UP/DOWN) for long notes
 *  - Recording overhaul: SD-direct note recording (up to 1hr), non-blocking
 *    stop + background upload task, persistent upload queue, abort+requeue
 *    on new recording, power-save mode (WiFi+screen off during notes)
 *  - New Tasks app on the Grid (list + mark-complete)
 *
 *  Previous: v0.7.0 Grid launcher, wallpaper, dynamic WiFi, Email/Notes/Alarms
 *
 *  Libraries required: TFT_eSPI, ArduinoJson, TJpg_Decoder
 *  Board settings: ESP32S3 Dev Module, Flash Mode: OPI 80MHz, PSRAM: OPI PSRAM
 *  Port: COM6 (UART micro-USB)
 */

#include <TFT_eSPI.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <time.h>
#include <SPI.h>
#include <SD.h>
#include <ArduinoJson.h>
#include <TJpg_Decoder.h>
#include <driver/i2s.h>

TFT_eSPI tft = TFT_eSPI();

// ============ TOUCH PINS ============
#define XM  1
#define YP  2
#define YM  7
#define XP 15

// ============ PHYSICAL BUTTONS ============
#define BTN_HOME  40
#define BTN_BELLA 41

unsigned long lastBtnTime = 0;
const int BTN_DEBOUNCE = 300;
bool lastHomeState = HIGH;
bool lastBellaState = HIGH;

// ============ LONG-PRESS / DISPLAY SLEEP ============
const unsigned long HOME_LONGPRESS_MS = 5000;   // hold HOME 5s to sleep display
unsigned long homePressStartTime = 0;
bool homeLongPressFired = false;
bool displayAsleep = false;

// ============ SESSION ID (for /live/talk_audio) ============
String handheldSessionId = "";

// ============ SD CARD PINS ============
#define SD_CS   42
#define SD_MOSI 47
#define SD_MISO 21
#define SD_SCK  48

SPIClass sdSPI(HSPI);
bool sdMounted = false;
uint64_t sdTotalBytes = 0;
uint64_t sdUsedBytes = 0;
int sdFileCount = 0;
String sdCardType = "Unknown";

// ============ I2S MIC PINS (INMP441) ============
#define I2S_PORT    I2S_NUM_0
#define I2S_SCK     8
#define I2S_WS      17
#define I2S_SD_PIN  18
#define SAMPLE_RATE 16000

// ============ BATTERY ADC (GPIO 4) ============
#define BATTERY_ADC_PIN 4
float batteryVoltage = 0.0;
int batteryPercent = -1;  // -1 = not yet read
unsigned long lastBatteryRead = 0;
const int BATTERY_READ_INTERVAL = 15000;

// ============ NOTE RECORDING: SD-DIRECT + QUEUE ============
#define NOTE_MAX_RECORD_SECONDS 3600   // 1 hour cap for note/lecture recording
#define MAX_NOTE_QUEUE 5

struct NoteQueueItem {
  String path;       // full multipart-envelope file on SD
  String accuracy;
  unsigned long timestamp;
};
NoteQueueItem noteQueue[MAX_NOTE_QUEUE];
int noteQueueCount = 0;

File noteRecordFile;
String noteRecordPath = "";

// Background upload task state (Core 0)
WiFiClientSecure uploadSecClient;
HTTPClient uploadHttp;
File uploadFile;
volatile bool uploadInProgress = false;
volatile bool uploadAbortRequested = false;

// ============ RECORDING STATE ============
int16_t* audioBuffer = nullptr;
uint32_t audioBufferSize = 0;       // max samples
uint32_t recordedSamples = 0;       // actual recorded
bool isRecording = false;
bool isNoteRecording = false;   // true = note recording → /notes/from-audio, false = voice chat → /live/talk_audio
bool micDebugPrinted = false;  // one-time raw-I2S debug print per recording
unsigned long recordStartTime = 0;
int currentAudioLevel = 0;          // 0-100 for visualization
const uint32_t MAX_RECORD_SECONDS = 15;
const uint32_t MAX_SAMPLES = SAMPLE_RATE * MAX_RECORD_SECONDS;

// ============ RESPONSE STATE ============
String bellaTranscription = "";
String bellaResponse = "";
int responseScrollY = 0;
int responseMaxScroll = 0;

// ============ WIFI CONFIG (dynamic — synced from server) ============
#define MAX_WIFI_NETWORKS 10
struct WiFiCred {
  String ssid;
  String password;
  int priority;
};
WiFiCred wifiCredentials[MAX_WIFI_NETWORKS];
int wifiCredCount = 0;
// Hardcoded fallback (always tried last if dynamic list fails)
const char* FALLBACK_SSID1 = "";
const char* FALLBACK_PASS1 = "";
const char* FALLBACK_SSID2 = "";
const char* FALLBACK_PASS2 = "";

// ============ WALLPAPER STATE ============
bool hasWallpaper = false;

// ============ GRID STATE ============
#define GRID_COLS 3
#define GRID_ROWS 3
#define GRID_ITEMS 7
int gridIndex = 0;

struct GridItem {
  const char* label;
  const char* icon;   // single char for display
  uint16_t color;
};

// Defined after color constants below

// ============ EMAIL STATE ============
#define MAX_EMAILS 10
struct EmailItem {
  int id;
  String subject;
  String purpose;     // one-line summary
  String follow_up;   // action recommendation
  String from_name;
};
EmailItem emails[MAX_EMAILS];
int emailCount = 0;
int emailIndex = 0;
int emailScroll = 0;
bool emailsLoaded = false;
String emailError = "";
int viewingEmailIdx = -1;

// ============ NOTES STATE ============
#define MAX_NOTES 10
struct NoteItem {
  int id;
  String title;
  String body;
};
NoteItem notes[MAX_NOTES];
int noteCount = 0;
int noteIndex = 0;
int noteScroll = 0;
bool notesLoaded = false;
String notesError = "";
int viewingNoteIdx = -1;
String noteAccuracy = "basic";  // "basic" or "extreme"

// ============ ALARMS STATE ============
#define MAX_ALARMS 10
struct AlarmItem {
  int id;
  int hour;
  int minute;
  String label;
  bool enabled;
};
AlarmItem alarms[MAX_ALARMS];
int alarmCount = 0;
int alarmIndex = 0;
int alarmScroll = 0;
bool alarmsLoaded = false;
String alarmsError = "";

// ============ TASKS STATE ============
#define MAX_TASKS 10
struct TaskItem {
  int id;
  String title;
  String due_info;
  bool completed;
};
TaskItem tasksList[MAX_TASKS];
int taskCount = 0;
int taskIndex = 0;
int taskScroll = 0;
bool tasksLoaded = false;
String tasksError = "";

// ============ NOTE DETAIL SCROLL ============
bool viewingNoteDetail = false;
int noteDetailScrollY = 0;
int noteDetailMaxScroll = 0;

// ============ SERVER (Funnel only) ============
const char* SERVER_FUNNEL = "";
const char* SERVER_HOST = "";

// ============ WIFI STATE ============
bool wifiConnected = false;
unsigned long lastWifiCheck = 0;
const int WIFI_RECONNECT_INTERVAL = 15000;

// ============ HEARTBEAT STATE ============
volatile bool lastHeartbeatOk = false;
volatile bool heartbeatInProgress = false;
volatile unsigned long lastHeartbeatTime = 0;
const int HEARTBEAT_INTERVAL = 30000;
volatile bool screenDirtyFromHB = false;

// ============ NTP CONFIG ============
const char* NTP_SERVER = "pool.ntp.org";
const long  GMT_OFFSET = 19800;
const int   DST_OFFSET = 0;
bool ntpSynced = false;
int lastConnectedNetwork = -1;
unsigned long lastNtpAttempt = 0;
const int NTP_RETRY_INTERVAL = 4000;

// ============ CLOCK UPDATE ============
int lastDisplayedMinute = -1;

// ============ COLORS ============
#define COL_BG        TFT_BLACK
#define COL_ACCENT    0x07FF    // cyan
#define COL_BAR_BG    0x1082
#define COL_TEXT       TFT_WHITE
#define COL_TEXT_DIM  0x7BEF
#define COL_HIGHLIGHT 0x0018
#define COL_ICON_OK   0x07E0    // green
#define COL_ICON_BAD  0xF800    // red
#define COL_BATTERY   0xFFE0    // yellow
#define COL_REC_RED   0xF800    // recording indicator
#define COL_MIC_BLUE  0x04FF    // mic level bar
#define COL_GRID_NOTES  0x07E0  // green
#define COL_GRID_EMAIL  0xFD20  // orange
#define COL_GRID_ALARM  0xF81F  // magenta
#define COL_GRID_TASKS  0xFFE0  // yellow
#define COL_GRID_FILES  0x07FF  // cyan
#define COL_GRID_CHAT   0x001F  // blue
#define COL_GRID_SETTINGS 0x7BEF // grey

GridItem gridItems[GRID_ITEMS] = {
  {"Notes",    "N", COL_GRID_NOTES},
  {"Email",    "E", COL_GRID_EMAIL},
  {"Alarms",   "A", COL_GRID_ALARM},
  {"Tasks",    "T", COL_GRID_TASKS},
  {"Files",    "F", COL_GRID_FILES},
  {"Chat",     "C", COL_GRID_CHAT},
  {"Settings", "S", COL_GRID_SETTINGS}
};

// ============ SCREEN STATES ============
enum Screen {
  SCREEN_BOOT,
  SCREEN_CLOCK,
  SCREEN_GRID,
  SCREEN_MENU,
  SCREEN_SUBMENU,
  SCREEN_LEAF,
  SCREEN_BELLA_RECORD,
  SCREEN_BELLA_PROCESS,
  SCREEN_BELLA_RESPONSE,
  SCREEN_FILES,
  SCREEN_IMAGE_VIEW,
  SCREEN_FILE_INFO,
  SCREEN_EMAIL_LIST,
  SCREEN_EMAIL_DETAIL,
  SCREEN_NOTES_LIST,
  SCREEN_NOTES_ACCURACY,
  SCREEN_ALARMS_LIST,
  SCREEN_TASKS_LIST
};

Screen currentScreen = SCREEN_BOOT;
bool screenDirty = true;

// ============ SERVER FILE LIST ============
#define MAX_SERVER_FILES 20

struct ServerFile {
  String name;
  int size;
  bool isImage;
};

ServerFile serverFiles[MAX_SERVER_FILES];
int serverFileCount = 0;
int fileIndex = 0;
int fileScroll = 0;
bool fileListLoaded = false;
String fileListError = "";

// ============ IMAGE VIEWER ============
uint8_t* jpegBuffer = nullptr;
size_t jpegSize = 0;
String viewingFileName = "";

bool tjpg_tft_output(int16_t x, int16_t y, uint16_t w, uint16_t h, uint16_t* bitmap) {
  if (y >= tft.height()) return 0;
  tft.pushImage(x, y, w, h, bitmap);
  return 1;
}

// ============ MENU SYSTEM (Settings submenu only — main menu replaced by Grid) ============
#define MAX_ITEMS_PER_MENU 7

struct MenuDef {
  const char* title;
  const char* items[MAX_ITEMS_PER_MENU];
  int itemCount;
  int childMenuId[MAX_ITEMS_PER_MENU];
};

#define MENU_SETTINGS  0

#define LEAF_PLACEHOLDER -1
#define LEAF_DEVICE_INFO -2
#define LEAF_FILES       -3
#define LEAF_WIFI_INFO    -4
#define LEAF_DISPLAY_INFO -5
#define LEAF_ABOUT        -6
const int MENU_COUNT_TOTAL = 1;

MenuDef menus[MENU_COUNT_TOTAL] = {
  {
    "Settings",
    {"WiFi", "Display", "Device Info", "About"},
    4,
    {LEAF_WIFI_INFO, LEAF_DISPLAY_INFO, LEAF_DEVICE_INFO, LEAF_ABOUT}
  }
};

// ============ NAVIGATION STACK ============
#define NAV_STACK_MAX 5

struct NavState {
  int menuId;
  int menuIndex;
  int scrollOffset;
  Screen screen;
};

NavState navStack[NAV_STACK_MAX];
int navDepth = 0;

int curMenuId = MENU_SETTINGS;
int curIndex = 0;
int curScroll = 0;

String leafTitle = "";
String leafBody = "";

const int VISIBLE_ITEMS = 4;

// ============ TIMING ============
unsigned long bootStart = 0;
const int BOOT_DURATION = 2500;
unsigned long lastTouchTime = 0;
const int TOUCH_DEBOUNCE = 300;

// ===================================================
//  SD CARD FUNCTIONS
// ===================================================

// ===================================================
//  BATTERY ADC (GPIO 4)
//  Circuit: R1(100K) + R2(100K) divider with 1uF cap across R2 for filtering,
//  plus an extra 100K resistor in series between the divider tap and GPIO4
//  (protection resistor). R1=R2 means the divider ratio is still 1:2 (multiply
//  by 2), but that series 100K adds real source impedance, which the ESP32
//  ADC's sample-and-hold cap needs time to settle against — a single fast
//  analogRead() will be noisy/wrong with this much source resistance. We
//  average several samples with small gaps to let it settle properly.
// ===================================================

int readBatteryPercent() {
  const int numSamples = 12;
  uint32_t total_mv = 0;
  int validSamples = 0;

  for (int i = 0; i < numSamples; i++) {
    uint32_t mv = analogReadMilliVolts(BATTERY_ADC_PIN);
    // Discard the first couple — they're the least settled against the
    // 100K source impedance
    if (i >= 2) {
      total_mv += mv;
      validSamples++;
    }
    delayMicroseconds(200);
  }

  uint32_t avg_mv = (validSamples > 0) ? (total_mv / validSamples) : 0;
  batteryVoltage = (avg_mv / 1000.0) * 2.0;  // R1=R2 divider halves the real voltage

  static unsigned long lastDebugPrint = 0;
  if (millis() - lastDebugPrint > 10000) {
    lastDebugPrint = millis();
    Serial.printf("Battery DEBUG: raw avg=%u mV at pin, computed Vbat=%.3fV\n", avg_mv, batteryVoltage);
  }

  float pct;
  if (batteryVoltage >= 4.2) pct = 100.0;
  else if (batteryVoltage <= 3.3) pct = 0.0;
  else pct = (batteryVoltage - 3.3) / (4.2 - 3.3) * 100.0;

  return constrain((int)pct, 0, 100);
}

void batteryMaintain() {
  if (millis() - lastBatteryRead >= BATTERY_READ_INTERVAL) {
    lastBatteryRead = millis();
    int newPct = readBatteryPercent();
    if (abs(newPct - batteryPercent) >= 2) {  // only redraw on meaningful change
      batteryPercent = newPct;
      screenDirty = true;
    } else {
      batteryPercent = newPct;
    }
  }
}

int countFiles(File dir) {
  int count = 0;
  File entry;
  while (entry = dir.openNextFile()) {
    if (!entry.isDirectory()) count++;
    else count += countFiles(entry);
    entry.close();
  }
  return count;
}

bool initSD() {
  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  if (!SD.begin(SD_CS, sdSPI, 4000000)) {
    Serial.println("SD: Mount FAILED");
    sdMounted = false;
    return false;
  }
  uint8_t cardType = SD.cardType();
  if (cardType == CARD_NONE) {
    Serial.println("SD: No card detected");
    sdMounted = false;
    return false;
  }
  sdMounted = true;
  sdTotalBytes = SD.totalBytes();
  sdUsedBytes = SD.usedBytes();
  if (cardType == CARD_MMC)       sdCardType = "MMC";
  else if (cardType == CARD_SD)   sdCardType = "SD";
  else if (cardType == CARD_SDHC) sdCardType = "SDHC";
  File root = SD.open("/");
  sdFileCount = countFiles(root);
  root.close();
  Serial.printf("SD: Mounted! Type=%s  Size=%.1f MB  Files=%d\n",
    sdCardType.c_str(), sdTotalBytes / (1024.0 * 1024.0), sdFileCount);
  if (!SD.exists("/bella"))       SD.mkdir("/bella");
  if (!SD.exists("/bella/audio")) SD.mkdir("/bella/audio");
  if (!SD.exists("/bella/files")) SD.mkdir("/bella/files");
  return true;
}

// ===================================================
//  I2S MIC FUNCTIONS
// ===================================================

bool initI2S() {
  i2s_config_t i2s_config = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
    .sample_rate = SAMPLE_RATE,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
    .channel_format = I2S_CHANNEL_FMT_ONLY_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 8,
    .dma_buf_len = 1024,
    .use_apll = false,
    .tx_desc_auto_clear = false,
    .fixed_mclk = 0
  };

  i2s_pin_config_t pin_config = {
    .bck_io_num = I2S_SCK,
    .ws_io_num = I2S_WS,
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = I2S_SD_PIN
  };

  esp_err_t err = i2s_driver_install(I2S_PORT, &i2s_config, 0, NULL);
  if (err != ESP_OK) {
    Serial.printf("I2S: driver install failed: %d\n", err);
    return false;
  }

  err = i2s_set_pin(I2S_PORT, &pin_config);
  if (err != ESP_OK) {
    Serial.printf("I2S: set pin failed: %d\n", err);
    return false;
  }

  i2s_zero_dma_buffer(I2S_PORT);
  Serial.println("I2S: Mic initialized (INMP441)");
  return true;
}

bool allocateAudioBuffer() {
  if (audioBuffer) return true;  // already allocated
  audioBufferSize = MAX_SAMPLES;
  if (psramFound()) {
    audioBuffer = (int16_t*)ps_malloc(audioBufferSize * sizeof(int16_t));
  } else {
    audioBuffer = (int16_t*)malloc(audioBufferSize * sizeof(int16_t));
  }
  if (!audioBuffer) {
    Serial.println("Audio: buffer allocation FAILED");
    audioBufferSize = 0;
    return false;
  }
  Serial.printf("Audio: buffer allocated (%d KB in %s)\n",
    (audioBufferSize * 2) / 1024, psramFound() ? "PSRAM" : "RAM");
  return true;
}

void freeAudioBuffer() {
  if (audioBuffer) {
    free(audioBuffer);
    audioBuffer = nullptr;
    audioBufferSize = 0;
    recordedSamples = 0;
  }
}

// Read one chunk of I2S data. For voice chat: append to RAM audioBuffer.
// For note recording: write raw PCM directly to noteRecordFile on SD.
// Returns peak level (0-100) for visualization
int readI2SChunk() {
  uint32_t maxSamples = isNoteRecording ? (SAMPLE_RATE * NOTE_MAX_RECORD_SECONDS) : audioBufferSize;
  if (!isRecording || recordedSamples >= maxSamples) return 0;

  int32_t rawBuffer[256];
  size_t bytesRead = 0;

  esp_err_t err = i2s_read(I2S_PORT, rawBuffer, sizeof(rawBuffer), &bytesRead, pdMS_TO_TICKS(10));
  if (err != ESP_OK || bytesRead == 0) return 0;

  if (!micDebugPrinted) {
    micDebugPrinted = true;
    Serial.printf("I2S DEBUG: err=%d bytesRead=%u samplesRead=%u\n", err, (unsigned)bytesRead, (unsigned)(bytesRead / 4));
  }

  int samplesRead = bytesRead / 4;  // 32-bit per sample
  int32_t peak = 0;

  if (isNoteRecording) {
    // Write directly to SD file — convert 32-bit I2S samples to 16-bit PCM on the fly
    static int16_t sdWriteChunk[256];
    int chunkLen = 0;
    for (int i = 0; i < samplesRead; i++) {
      int16_t sample = (int16_t)(rawBuffer[i] >> 16);
      sdWriteChunk[chunkLen++] = sample;
      int32_t absSample = abs((int32_t)sample);
      if (absSample > peak) peak = absSample;
    }
    if (chunkLen > 0) {
      if (!noteRecordFile) {
        Serial.println("ERROR: noteRecordFile invalid during recording!");
        isRecording = false;
        return 0;
      }
      size_t written = noteRecordFile.write((uint8_t*)sdWriteChunk, chunkLen * 2);
      if (written == 0) {
        Serial.println("ERROR: SD write returned 0 bytes — card full or error");
        isRecording = false;
        return 0;
      }
      recordedSamples += chunkLen;
    }
  } else {
    // RAM buffer path (voice chat)
    for (int i = 0; i < samplesRead && recordedSamples < audioBufferSize; i++) {
      int16_t sample = (int16_t)(rawBuffer[i] >> 16);
      audioBuffer[recordedSamples++] = sample;
      int32_t absSample = abs((int32_t)sample);
      if (absSample > peak) peak = absSample;
    }
  }

  int level = map(constrain(peak, 0, 20000), 0, 20000, 0, 100);
  return level;
}

// ===================================================
//  WAV HEADER
// ===================================================

void writeWavHeader(uint8_t* header, uint32_t dataSize) {
  uint32_t fileSize = dataSize + 36;
  uint16_t channels = 1;
  uint16_t bitsPerSample = 16;
  uint32_t sampleRate = SAMPLE_RATE;
  uint32_t byteRate = sampleRate * channels * bitsPerSample / 8;
  uint16_t blockAlign = channels * bitsPerSample / 8;
  uint16_t audioFormat = 1;  // PCM
  uint32_t subchunk1Size = 16;

  memcpy(header, "RIFF", 4);
  memcpy(header + 4, &fileSize, 4);
  memcpy(header + 8, "WAVE", 4);
  memcpy(header + 12, "fmt ", 4);
  memcpy(header + 16, &subchunk1Size, 4);
  memcpy(header + 20, &audioFormat, 2);
  memcpy(header + 22, &channels, 2);
  memcpy(header + 24, &sampleRate, 4);
  memcpy(header + 28, &byteRate, 4);
  memcpy(header + 32, &blockAlign, 2);
  memcpy(header + 34, &bitsPerSample, 2);
  memcpy(header + 36, "data", 4);
  memcpy(header + 40, &dataSize, 4);
}

// ===================================================
//  NOTE QUEUE PERSISTENCE (survives reboot)
// ===================================================

void saveNoteQueueToSD() {
  if (!sdMounted) return;
  JsonDocument doc;
  JsonArray arr = doc["items"].to<JsonArray>();
  for (int i = 0; i < noteQueueCount; i++) {
    JsonObject o = arr.add<JsonObject>();
    o["path"] = noteQueue[i].path;
    o["accuracy"] = noteQueue[i].accuracy;
    o["timestamp"] = noteQueue[i].timestamp;
  }
  File f = SD.open("/bella/notequeue.json", FILE_WRITE);
  if (f) {
    serializeJson(doc, f);
    f.close();
  }
}

void loadNoteQueueFromSD() {
  if (!sdMounted || !SD.exists("/bella/notequeue.json")) return;
  File f = SD.open("/bella/notequeue.json", FILE_READ);
  if (!f) return;
  String payload = f.readString();
  f.close();
  JsonDocument doc;
  if (deserializeJson(doc, payload)) return;
  JsonArray arr = doc["items"];
  noteQueueCount = 0;
  for (JsonObject o : arr) {
    if (noteQueueCount >= MAX_NOTE_QUEUE) break;
    String path = o["path"].as<String>();
    if (!SD.exists(path)) continue;  // file gone, skip
    noteQueue[noteQueueCount].path = path;
    noteQueue[noteQueueCount].accuracy = o["accuracy"].as<String>();
    noteQueue[noteQueueCount].timestamp = o["timestamp"] | 0;
    noteQueueCount++;
  }
  Serial.printf("Note queue: restored %d pending item(s) from SD\n", noteQueueCount);
}

void enqueueNoteUpload(const String& path, const String& accuracy) {
  if (noteQueueCount >= MAX_NOTE_QUEUE) {
    Serial.println("Note queue: FULL, dropping oldest to make room");
    // Remove oldest (index 0), shift down
    SD.remove(noteQueue[0].path);
    for (int i = 1; i < noteQueueCount; i++) noteQueue[i - 1] = noteQueue[i];
    noteQueueCount--;
  }
  noteQueue[noteQueueCount].path = path;
  noteQueue[noteQueueCount].accuracy = accuracy;
  noteQueue[noteQueueCount].timestamp = millis();
  noteQueueCount++;
  saveNoteQueueToSD();
  Serial.printf("Note queue: added %s (accuracy=%s), queue size now %d\n", path.c_str(), accuracy.c_str(), noteQueueCount);
}

void removeNoteQueueItem(int idx) {
  if (idx < 0 || idx >= noteQueueCount) return;
  for (int i = idx + 1; i < noteQueueCount; i++) noteQueue[i - 1] = noteQueue[i];
  noteQueueCount--;
  saveNoteQueueToSD();
}

// ===================================================
//  NOTE RECORDING: SD-DIRECT MULTIPART FILE
// ===================================================
// The file on SD IS the complete HTTP multipart body:
// [preamble: boundary + accuracy field + device_id field + audio part header]
// [44-byte WAV header — patched with real size once recording stops]
// [raw PCM samples, written live as they're captured]
// [postamble: closing boundary]
// This lets us stream the finished file straight to the socket with zero
// extra copies or RAM buffering.

const char* NOTE_BOUNDARY = "----BellaNote";

bool startNoteRecordingSD() {
  if (!sdMounted) {
    Serial.println("Note recording: SD not mounted");
    return false;
  }

  char pathBuf[48];
  sprintf(pathBuf, "/bella/audio/rec_%lu.pcm", millis());
  noteRecordPath = String(pathBuf);

  noteRecordFile = SD.open(noteRecordPath, FILE_WRITE);
  if (!noteRecordFile) {
    Serial.println("Note recording: failed to open PCM file on SD");
    return false;
  }

  Serial.printf("Note recording: file opened OK (%s)\n", noteRecordPath.c_str());
  return true;
}

void finishNoteRecordingAndQueue() {
  if (!noteRecordFile) return;
  noteRecordFile.close();

  uint32_t pcmDataSize = recordedSamples * 2;
  Serial.printf("Note recording: finalized PCM (%s, %.1f sec, %u bytes)\n",
    noteRecordPath.c_str(), recordedSamples / (float)SAMPLE_RATE, pcmDataSize);

  // Build the complete multipart upload file from scratch
  // (no seeking needed — WAV header is written with the correct size from the start)
  String datPath = noteRecordPath;
  datPath.replace(".pcm", ".dat");

  File datFile = SD.open(datPath, FILE_WRITE);
  if (!datFile) {
    Serial.println("Note recording: failed to create upload .dat file");
    enqueueNoteUpload(noteRecordPath, noteAccuracy);  // fallback: queue the raw PCM
    noteRecordPath = "";
    return;
  }

  String boundary = NOTE_BOUNDARY;

  // Multipart preamble: accuracy field
  String accField = "--" + boundary + "\r\n"
                    "Content-Disposition: form-data; name=\"accuracy\"\r\n\r\n" +
                    noteAccuracy + "\r\n";
  datFile.print(accField);

  // Multipart preamble: device_id field
  String devField = "--" + boundary + "\r\n"
                    "Content-Disposition: form-data; name=\"device_id\"\r\n\r\n"
                    "bella-handheld\r\n";
  datFile.print(devField);

  // Multipart preamble: file field header
  String fileHeader = "--" + boundary + "\r\n"
                      "Content-Disposition: form-data; name=\"file\"; filename=\"note.wav\"\r\n"
                      "Content-Type: audio/wav\r\n\r\n";
  datFile.print(fileHeader);

  // WAV header (correct size from the start — no patching needed)
  uint8_t wavHeader[44];
  writeWavHeader(wavHeader, pcmDataSize);
  datFile.write(wavHeader, 44);

  // Copy PCM data from the raw recording file
  File pcmFile = SD.open(noteRecordPath, FILE_READ);
  if (pcmFile) {
    uint8_t copyBuf[512];
    while (pcmFile.available()) {
      size_t bytesRead = pcmFile.read(copyBuf, sizeof(copyBuf));
      if (bytesRead > 0) datFile.write(copyBuf, bytesRead);
    }
    pcmFile.close();
  }

  // Multipart postamble
  String postamble = "\r\n--" + boundary + "--\r\n";
  datFile.print(postamble);

  datFile.close();

  // Delete the raw PCM file — we only need the .dat for uploading
  SD.remove(noteRecordPath);

  Serial.printf("Note recording: built upload file %s\n", datPath.c_str());
  enqueueNoteUpload(datPath, noteAccuracy);
  noteRecordPath = "";
}

// ===================================================
//  ABORT IN-PROGRESS UPLOAD (called when a new recording starts)
// ===================================================

void abortCurrentUpload() {
  if (uploadInProgress) {
    uploadAbortRequested = true;
    uploadSecClient.stop();  // force-closes the socket, unblocks the background task
    Serial.println("Note upload: abort requested (new recording starting)");
  }
}

// ===================================================
//  BACKGROUND UPLOAD TASK — Core 0
// ===================================================

void noteUploadTask(void* param) {
  for (;;) {
    // NEVER touch SD while the main loop is recording to it — SD library is
    // not thread-safe across cores, concurrent access corrupts file handles
    if (!isRecording && !uploadInProgress && noteQueueCount > 0 && WiFi.status() == WL_CONNECTED) {
      uploadInProgress = true;
      uploadAbortRequested = false;

      String path = noteQueue[0].path;
      uploadFile = SD.open(path, FILE_READ);

      if (!uploadFile) {
        Serial.printf("Note upload: could not open %s, dropping from queue\n", path.c_str());
        removeNoteQueueItem(0);
        uploadInProgress = false;
      } else {
        size_t fileSize = uploadFile.size();
        uploadSecClient.setInsecure();
        uploadHttp.begin(uploadSecClient, String(SERVER_FUNNEL) + "/notes/from-audio");
        uploadHttp.addHeader("Content-Type", "multipart/form-data; boundary=" + String(NOTE_BOUNDARY));
        uploadHttp.setTimeout(120000);  // long recordings need a generous timeout

        Serial.printf("Note upload: sending %s (%u bytes)...\n", path.c_str(), (unsigned)fileSize);
        int code = uploadHttp.sendRequest("POST", &uploadFile, fileSize);
        uploadFile.close();
        uploadHttp.end();

        if (uploadAbortRequested) {
          Serial.println("Note upload: aborted mid-transfer, will retry from the start later");
          // Leave item in queue — it stays at index 0 and will be retried
        } else if (code == 200) {
          Serial.printf("Note upload: SUCCESS for %s\n", path.c_str());
          SD.remove(path);
          removeNoteQueueItem(0);
        } else {
          Serial.printf("Note upload: server returned %d, will retry later\n", code);
          vTaskDelay(pdMS_TO_TICKS(5000));  // small backoff before retrying same item
        }

        uploadInProgress = false;
      }
    }
    vTaskDelay(pdMS_TO_TICKS(1000));
  }
}

// ===================================================
//  SEND AUDIO TO SERVER
// ===================================================

bool sendAudioToServer() {
  if (recordedSamples == 0) return false;
  if (WiFi.status() != WL_CONNECTED) return false;

  uint32_t pcmDataSize = recordedSamples * 2;
  String boundary = "----BellaAudio";

  // session_id form field (sent before the audio part)
  String sessionField = "--" + boundary + "\r\n"
                    "Content-Disposition: form-data; name=\"session_id\"\r\n\r\n" +
                    handheldSessionId + "\r\n";

  String preamble = "--" + boundary + "\r\n"
                    "Content-Disposition: form-data; name=\"audio\"; filename=\"recording.wav\"\r\n"
                    "Content-Type: audio/wav\r\n\r\n";
  String postamble = "\r\n--" + boundary + "--\r\n";

  uint32_t wavFileSize = 44 + pcmDataSize;
  uint32_t totalSize = sessionField.length() + preamble.length() + wavFileSize + postamble.length();

  uint8_t* multipartBuffer;
  if (psramFound()) multipartBuffer = (uint8_t*)ps_malloc(totalSize);
  else multipartBuffer = (uint8_t*)malloc(totalSize);
  if (!multipartBuffer) {
    Serial.println("Audio: multipart buffer allocation failed");
    return false;
  }

  size_t offset = 0;
  memcpy(multipartBuffer + offset, sessionField.c_str(), sessionField.length());
  offset += sessionField.length();
  memcpy(multipartBuffer + offset, preamble.c_str(), preamble.length());
  offset += preamble.length();
  writeWavHeader(multipartBuffer + offset, pcmDataSize);
  offset += 44;
  memcpy(multipartBuffer + offset, audioBuffer, pcmDataSize);
  offset += pcmDataSize;
  memcpy(multipartBuffer + offset, postamble.c_str(), postamble.length());

  Serial.printf("Audio: sending %u bytes to server...\n", totalSize);

  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/live/talk_audio";
  http.begin(secClient, url);
  http.addHeader("Content-Type", "multipart/form-data; boundary=" + boundary);
  http.setTimeout(45000);

  int code = http.POST(multipartBuffer, totalSize);
  free(multipartBuffer);

  if (code != 200) {
    Serial.printf("Audio: server returned code %d\n", code);
    http.end();
    return false;
  }

  String responseBody = http.getString();
  http.end();

  Serial.printf("Audio: response (%d bytes): %s\n", responseBody.length(), responseBody.substring(0, 200).c_str());

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, responseBody);
  if (err) {
    Serial.printf("Audio: JSON parse error: %s\n", err.c_str());
    bellaTranscription = "";
    bellaResponse = responseBody.length() > 0 ? responseBody : "Server returned an invalid response.";
    return true;
  }

  if (doc.containsKey("transcription")) bellaTranscription = doc["transcription"].as<String>();
  else if (doc.containsKey("text")) bellaTranscription = doc["text"].as<String>();
  else bellaTranscription = "";

  if (doc.containsKey("response")) bellaResponse = doc["response"].as<String>();
  else if (doc.containsKey("reply")) bellaResponse = doc["reply"].as<String>();
  else if (doc.containsKey("message")) bellaResponse = doc["message"].as<String>();
  else bellaResponse = "Got a response but couldn't find the text field.";

  return true;
}
// ===================================================
//  WIFI FUNCTIONS
// ===================================================

void wifiScanAndConnect() {
  Serial.println("WiFi: Scanning...");
  int n = WiFi.scanNetworks();
  Serial.printf("WiFi: Found %d networks\n", n);

  // Try dynamic credentials first (sorted by priority desc from server)
  for (int p = 0; p < wifiCredCount; p++) {
    for (int i = 0; i < n; i++) {
      if (WiFi.SSID(i) == wifiCredentials[p].ssid) {
        Serial.printf("WiFi: Connecting to %s (dynamic)\n", wifiCredentials[p].ssid.c_str());
        WiFi.begin(wifiCredentials[p].ssid.c_str(), wifiCredentials[p].password.c_str());
        unsigned long start = millis();
        while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) delay(250);
        if (WiFi.status() == WL_CONNECTED) {
          wifiConnected = true;
          lastConnectedNetwork = p;
          Serial.printf("WiFi: Connected! IP: %s\n", WiFi.localIP().toString().c_str());
          configTime(GMT_OFFSET, DST_OFFSET, NTP_SERVER);  // fire NTP request immediately
          lastNtpAttempt = millis();
          WiFi.scanDelete();
          return;
        } else {
          Serial.printf("WiFi: Failed to connect to %s\n", wifiCredentials[p].ssid.c_str());
          WiFi.disconnect();
        }
      }
    }
  }

  // Try hardcoded fallback networks
  const char* fallbackSSIDs[] = {FALLBACK_SSID1, FALLBACK_SSID2};
  const char* fallbackPasses[] = {FALLBACK_PASS1, FALLBACK_PASS2};
  for (int f = 0; f < 2; f++) {
    for (int i = 0; i < n; i++) {
      if (WiFi.SSID(i) == fallbackSSIDs[f]) {
        Serial.printf("WiFi: Connecting to %s (fallback)\n", fallbackSSIDs[f]);
        WiFi.begin(fallbackSSIDs[f], fallbackPasses[f]);
        unsigned long start = millis();
        while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) delay(250);
        if (WiFi.status() == WL_CONNECTED) {
          wifiConnected = true;
          lastConnectedNetwork = 100 + f;
          Serial.printf("WiFi: Connected! IP: %s\n", WiFi.localIP().toString().c_str());
          configTime(GMT_OFFSET, DST_OFFSET, NTP_SERVER);  // fire NTP request immediately
          lastNtpAttempt = millis();
          WiFi.scanDelete();
          return;
        } else {
          WiFi.disconnect();
        }
      }
    }
  }

  WiFi.scanDelete();
  wifiConnected = false;
}

// ===================================================
//  WIFI CREDENTIAL SYNC (Server + SD cache)
// ===================================================

void loadWifiFromSD() {
  if (!sdMounted) return;
  if (!SD.exists("/bella/wifi.json")) return;
  
  File f = SD.open("/bella/wifi.json", FILE_READ);
  if (!f) return;
  
  String payload = f.readString();
  f.close();
  
  JsonDocument doc;
  if (deserializeJson(doc, payload)) return;
  
  JsonArray networks = doc["networks"];
  wifiCredCount = 0;
  for (JsonObject net : networks) {
    if (wifiCredCount >= MAX_WIFI_NETWORKS) break;
    wifiCredentials[wifiCredCount].ssid = net["ssid"].as<String>();
    wifiCredentials[wifiCredCount].password = net["password"].as<String>();
    wifiCredentials[wifiCredCount].priority = net["priority"] | 0;
    wifiCredCount++;
  }
  Serial.printf("WiFi: Loaded %d networks from SD cache\n", wifiCredCount);
}

void syncWifiFromServer() {
  if (WiFi.status() != WL_CONNECTED) return;
  
  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/handheld/wifi";
  http.begin(secClient, url);
  http.setTimeout(10000);
  
  int code = http.GET();
  if (code != 200) { http.end(); return; }
  
  String payload = http.getString();
  http.end();
  
  JsonDocument doc;
  if (deserializeJson(doc, payload)) return;
  
  JsonArray networks = doc["networks"];
  wifiCredCount = 0;
  for (JsonObject net : networks) {
    if (wifiCredCount >= MAX_WIFI_NETWORKS) break;
    wifiCredentials[wifiCredCount].ssid = net["ssid"].as<String>();
    wifiCredentials[wifiCredCount].password = net["password"].as<String>();
    wifiCredentials[wifiCredCount].priority = net["priority"] | 0;
    wifiCredCount++;
  }
  Serial.printf("WiFi: Synced %d networks from server\n", wifiCredCount);
  
  // Cache to SD
  if (sdMounted) {
    File f = SD.open("/bella/wifi.json", FILE_WRITE);
    if (f) {
      f.print(payload);
      f.close();
      Serial.println("WiFi: Cached to SD");
    }
  }
}

// ===================================================
//  WALLPAPER DOWNLOAD
// ===================================================

void checkAndDownloadWallpaper() {
  // Check SD cache first
  if (sdMounted && SD.exists("/bella/wallpaper.jpg")) {
    hasWallpaper = true;
    Serial.println("Wallpaper: Found cached on SD");
    return;
  }
  
  // Try downloading from server
  if (WiFi.status() != WL_CONNECTED) return;
  
  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/handheld/wallpaper";
  http.begin(secClient, url);
  http.setTimeout(15000);
  
  int code = http.GET();
  if (code != 200) {
    http.end();
    hasWallpaper = false;
    Serial.println("Wallpaper: None set on server");
    return;
  }
  
  int contentLength = http.getSize();
  if (contentLength <= 0 || contentLength > 500000) {
    http.end();
    return;
  }
  
  uint8_t* buf;
  if (psramFound()) buf = (uint8_t*)ps_malloc(contentLength);
  else buf = (uint8_t*)malloc(contentLength);
  if (!buf) { http.end(); return; }
  
  WiFiClient* stream = http.getStreamPtr();
  size_t offset = 0;
  unsigned long dlStart = millis();
  while (http.connected() && offset < (size_t)contentLength) {
    size_t avail = stream->available();
    if (avail) {
      size_t toRead = min(avail, (size_t)(contentLength - offset));
      offset += stream->readBytes(buf + offset, toRead);
    } else { delay(10); }
    if (millis() - dlStart > 15000) break;
  }
  http.end();
  
  if (offset > 100 && sdMounted) {
    File f = SD.open("/bella/wallpaper.jpg", FILE_WRITE);
    if (f) {
      f.write(buf, offset);
      f.close();
      hasWallpaper = true;
      Serial.printf("Wallpaper: Downloaded and cached (%d bytes)\n", offset);
    }
  }
  free(buf);
}

bool didPostConnectSyncThisBoot = false;

void wifiMaintain() {
  // Restored to the proven v0.6.0 pattern: synchronous, blocking reconnect
  // called directly from the main loop, no separate task.
  if (WiFi.status() == WL_CONNECTED) {
    if (!wifiConnected) { wifiConnected = true; screenDirty = true; }
    return;
  }
  if (wifiConnected) {
    wifiConnected = false;
    lastHeartbeatOk = false;
    screenDirty = true;
    Serial.println("WiFi: Connection lost");
  }
  if (millis() - lastWifiCheck >= WIFI_RECONNECT_INTERVAL) {
    lastWifiCheck = millis();
    wifiScanAndConnect();
    if (wifiConnected) {
      screenDirty = true;
      if (!didPostConnectSyncThisBoot) {
        didPostConnectSyncThisBoot = true;
        syncWifiFromServer();
        checkAndDownloadWallpaper();
        screenDirty = true;
      }
    }
  }
}

// ===================================================
//  NTP RETRY
// ===================================================

void ntpMaintain() {
  if (ntpSynced || !wifiConnected) return;

  // Cheap, near-instant check every loop tick — configTime() already fired in
  // wifiScanAndConnect(), so SNTP may well have resolved already by now.
  struct tm timeinfo;
  if (getLocalTime(&timeinfo, 5)) {
    ntpSynced = true;
    screenDirty = true;
    char timeBuf[20];
    strftime(timeBuf, sizeof(timeBuf), "%H:%M:%S %d/%m/%Y", &timeinfo);
    Serial.printf("NTP: Synced! Time: %s\n", timeBuf);
    return;
  }

  // Fallback: re-fire the SNTP request periodically in case the first one was lost
  if (millis() - lastNtpAttempt >= NTP_RETRY_INTERVAL) {
    lastNtpAttempt = millis();
    configTime(GMT_OFFSET, DST_OFFSET, NTP_SERVER);
  }
}

// ===================================================
//  HEARTBEAT — Core 0
// ===================================================

void heartbeatTask(void* param) {
  for (;;) {
    vTaskDelay(pdMS_TO_TICKS(HEARTBEAT_INTERVAL));
    if (WiFi.status() != WL_CONNECTED) {
      lastHeartbeatOk = false;
      screenDirtyFromHB = true;
      continue;
    }
    heartbeatInProgress = true;
    WiFiClientSecure secClient;
    secClient.setInsecure();
    HTTPClient http;
    String url = String(SERVER_FUNNEL) + "/heartbeat?device_id=bella-handheld&status=online";
    http.begin(secClient, url);
    http.setTimeout(8000);
    int code = http.POST("");
    http.end();
    bool ok = (code >= 200 && code < 300);
    lastHeartbeatOk = ok;
    lastHeartbeatTime = millis();
    heartbeatInProgress = false;
    screenDirtyFromHB = true;
    Serial.printf("Heartbeat -> Funnel  code=%d %s\n", code, ok ? "OK" : "FAILED");
  }
}

// ===================================================
//  SERVER FILE LIST
// ===================================================

bool isImageFile(const String& name) {
  String lower = name;
  lower.toLowerCase();
  return lower.endsWith(".jpg") || lower.endsWith(".jpeg") ||
         lower.endsWith(".png") || lower.endsWith(".bmp");
}

String formatSize(int bytes) {
  if (bytes < 1024) return String(bytes) + " B";
  if (bytes < 1048576) return String(bytes / 1024.0, 1) + " KB";
  return String(bytes / 1048576.0, 1) + " MB";
}

void fetchFileList() {
  fileListLoaded = false;
  fileListError = "";
  serverFileCount = 0;

  if (WiFi.status() != WL_CONNECTED) {
    fileListError = "WiFi not connected";
    return;
  }

  tft.fillRect(0, 30, 320, 180, COL_BG);
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(80, 110);
  tft.print("Loading...");

  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/files/";
  http.begin(secClient, url);
  http.setTimeout(10000);

  int code = http.GET();
  if (code != 200) {
    fileListError = "Server error: " + String(code);
    http.end();
    return;
  }

  String payload = http.getString();
  http.end();

  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, payload);
  if (err) {
    fileListError = "JSON parse error";
    return;
  }

  JsonArray files = doc["files"];
  serverFileCount = 0;
  for (JsonObject f : files) {
    if (serverFileCount >= MAX_SERVER_FILES) break;
    serverFiles[serverFileCount].name = f["filename"].as<String>();
    serverFiles[serverFileCount].size = f["size"].as<int>();
    serverFiles[serverFileCount].isImage = isImageFile(serverFiles[serverFileCount].name);
    serverFileCount++;
  }

  fileListLoaded = true;
  fileIndex = 0;
  fileScroll = 0;
  Serial.printf("Files: loaded %d files from server\n", serverFileCount);
}

// ===================================================
//  IMAGE DOWNLOAD + DISPLAY
// ===================================================

String urlEncodeFilename(const String& filename) {
  String encoded = "";
  for (unsigned int i = 0; i < filename.length(); i++) {
    char c = filename.charAt(i);
    if (c == ' ') encoded += "%20";
    else if (c == '&') encoded += "%26";
    else if (c == '#') encoded += "%23";
    else if (c == '+') encoded += "%2B";
    else encoded += c;
  }
  return encoded;
}

String thumbCachePath(const String& filename) {
  String safe = filename;
  safe.replace(" ", "_");
  safe.replace(":", "_");
  if (safe.length() > 60) safe = safe.substring(0, 60);
  return "/bella/files/thumb_" + safe + ".jpg";
}

bool loadImageFromSD(const String& path) {
  File f = SD.open(path, FILE_READ);
  if (!f) return false;
  jpegSize = f.size();
  if (psramFound()) jpegBuffer = (uint8_t*)ps_malloc(jpegSize);
  else jpegBuffer = (uint8_t*)malloc(jpegSize);
  if (!jpegBuffer) { f.close(); return false; }
  f.read(jpegBuffer, jpegSize);
  f.close();
  return true;
}

void saveImageToSD(const String& path, uint8_t* data, size_t size) {
  if (!sdMounted) return;
  File f = SD.open(path, FILE_WRITE);
  if (!f) return;
  f.write(data, size);
  f.close();
}

bool downloadAndShowImage(const String& filename) {
  if (jpegBuffer) { free(jpegBuffer); jpegBuffer = nullptr; jpegSize = 0; }

  String cachePath = thumbCachePath(filename);
  bool fromCache = false;

  if (sdMounted && SD.exists(cachePath)) {
    tft.fillScreen(COL_BG);
    drawStatusBar("Loading...");
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setTextSize(2);
    tft.setCursor(70, 110);
    tft.print("Loading cache...");
    if (loadImageFromSD(cachePath)) fromCache = true;
  }

  if (!fromCache) {
    tft.fillScreen(COL_BG);
    drawStatusBar("Loading...");
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setTextSize(2);
    tft.setCursor(60, 100);
    tft.print("Downloading...");

    WiFiClientSecure secClient;
    secClient.setInsecure();
    HTTPClient http;
    String url = String(SERVER_FUNNEL) + "/files/thumbnail/" + urlEncodeFilename(filename) + "?width=320&height=240";
    http.begin(secClient, url);
    http.setTimeout(15000);

    int code = http.GET();
    if (code != 200) { http.end(); return false; }

    int contentLength = http.getSize();
    if (contentLength <= 0 || contentLength > 500000) contentLength = 500000;

    if (psramFound()) jpegBuffer = (uint8_t*)ps_malloc(contentLength);
    else jpegBuffer = (uint8_t*)malloc(contentLength);
    if (!jpegBuffer) { http.end(); return false; }

    WiFiClient* stream = http.getStreamPtr();
    size_t offset = 0;
    unsigned long downloadStart = millis();
    while (http.connected() && offset < (size_t)contentLength) {
      size_t available = stream->available();
      if (available) {
        size_t toRead = min(available, (size_t)(contentLength - offset));
        size_t readBytes = stream->readBytes(jpegBuffer + offset, toRead);
        offset += readBytes;
      } else { delay(10); }
      if (millis() - downloadStart > 15000) break;
    }
    http.end();
    jpegSize = offset;
    if (jpegSize < 100) { free(jpegBuffer); jpegBuffer = nullptr; jpegSize = 0; return false; }
    saveImageToSD(cachePath, jpegBuffer, jpegSize);
  }

  tft.fillScreen(COL_BG);
  TJpgDec.setJpgScale(1);
  uint16_t imgW = 0, imgH = 0;
  TJpgDec.getJpgSize(&imgW, &imgH, jpegBuffer, jpegSize);
  int offsetX = max(0, (320 - (int)imgW) / 2);
  int offsetY = max(0, (240 - (int)imgH) / 2);
  JRESULT result = TJpgDec.drawJpg(offsetX, offsetY, jpegBuffer, jpegSize);
  return (result == 0);
}

void freeImageBuffer() {
  if (jpegBuffer) { free(jpegBuffer); jpegBuffer = nullptr; jpegSize = 0; }
}

// ===================================================
//  TOUCH FUNCTIONS
// ===================================================

void restoreLCD() {
  pinMode(YP, OUTPUT); pinMode(XM, OUTPUT);
  pinMode(YM, OUTPUT); pinMode(XP, OUTPUT);
  digitalWrite(YM, HIGH); digitalWrite(XP, LOW);
}

int readZ() {
  pinMode(XP, OUTPUT); pinMode(YM, OUTPUT);
  digitalWrite(XP, LOW); digitalWrite(YM, HIGH);
  pinMode(XM, INPUT); pinMode(YP, INPUT);
  delay(3);
  int z = analogRead(XM);
  restoreLCD(); delay(5);
  return z;
}

int readX() {
  pinMode(XP, OUTPUT); pinMode(XM, OUTPUT);
  digitalWrite(XP, HIGH); digitalWrite(XM, LOW);
  pinMode(YP, INPUT); pinMode(YM, INPUT);
  delay(5);
  int x = analogRead(YP);
  restoreLCD(); delay(5);
  return x;
}

int readY() {
  pinMode(YP, OUTPUT); pinMode(YM, OUTPUT);
  digitalWrite(YP, HIGH); digitalWrite(YM, LOW);
  pinMode(XP, INPUT); pinMode(XM, INPUT);
  delay(5);
  int y = analogRead(XM);
  restoreLCD(); delay(5);
  return y;
}

String getZone(int x, int y) {
  int midX = 2000, midY = 2000;
  int diffX = x - midX, diffY = y - midY;
  if (abs(diffX) < 600 && abs(diffY) < 600) return "SELECT";
  if (abs(diffX) > abs(diffY)) return (diffX > 0) ? "UP" : "DOWN";
  return (diffY > 0) ? "RIGHT" : "LEFT";
}

// ===================================================
//  NAVIGATION HELPERS
// ===================================================

void pushNav() {
  if (navDepth < NAV_STACK_MAX) {
    navStack[navDepth].menuId = curMenuId;
    navStack[navDepth].menuIndex = curIndex;
    navStack[navDepth].scrollOffset = curScroll;
    navStack[navDepth].screen = currentScreen;
    navDepth++;
  }
}

void popNav() {
  if (navDepth > 0) {
    navDepth--;
    curMenuId = navStack[navDepth].menuId;
    curIndex = navStack[navDepth].menuIndex;
    curScroll = navStack[navDepth].scrollOffset;
    currentScreen = navStack[navDepth].screen;
    if (currentScreen == SCREEN_BOOT) currentScreen = SCREEN_CLOCK;
    screenDirty = true;
  }
}

void goHome() {
  // Cancel recording if active
  if (isRecording) {
    isRecording = false;
  }
  navDepth = 0;
  curMenuId = MENU_SETTINGS;
  curIndex = 0;
  curScroll = 0;
  gridIndex = 0;
  viewingNoteDetail = false;
  currentScreen = SCREEN_CLOCK;
  lastDisplayedMinute = -1;  // force clock redraw
  freeImageBuffer();
  screenDirty = true;
}

void openMenu(int menuId) {
  pushNav();
  curMenuId = menuId;
  curIndex = 0;
  curScroll = 0;
  currentScreen = SCREEN_SUBMENU;
  screenDirty = true;
}

void openLeaf(const char* title, const char* body) {
  pushNav();
  leafTitle = title;
  leafBody = body;
  currentScreen = SCREEN_LEAF;
  screenDirty = true;
}

// ===================================================
//  TEXT WRAPPING HELPER
// ===================================================

// Draws word-wrapped text and returns the Y position after the last line
int drawWrappedText(const String& text, int x, int y, int maxWidth, uint16_t color, uint16_t bgColor, int textSize) {
  tft.setTextColor(color, bgColor);
  tft.setTextSize(textSize);
  int charWidth = 6 * textSize;
  int lineHeight = 10 * textSize;
  int charsPerLine = maxWidth / charWidth;
  if (charsPerLine < 1) charsPerLine = 1;

  int pos = 0;
  while (pos < (int)text.length()) {
    // Find end of this line
    int lineEnd = min(pos + charsPerLine, (int)text.length());

    // If we're not at end of text, try to break at word boundary
    if (lineEnd < (int)text.length() && text.charAt(lineEnd) != ' ') {
      int lastSpace = -1;
      for (int i = lineEnd - 1; i > pos; i--) {
        if (text.charAt(i) == ' ') { lastSpace = i; break; }
      }
      if (lastSpace > pos) lineEnd = lastSpace;
    }

    // Handle newlines within the chunk
    int newlinePos = -1;
    for (int i = pos; i < lineEnd; i++) {
      if (text.charAt(i) == '\n') { newlinePos = i; break; }
    }
    if (newlinePos >= 0) lineEnd = newlinePos;

    String line = text.substring(pos, lineEnd);
    line.trim();

    if (y >= 24 && y < 220) {  // only draw if visible (between status bar and bottom bar)
      tft.setCursor(x, y);
      tft.print(line);
    }

    y += lineHeight;
    pos = lineEnd;
    // Skip the space or newline
    if (pos < (int)text.length() && (text.charAt(pos) == ' ' || text.charAt(pos) == '\n')) pos++;
  }

  return y;
}

// ===================================================
//  DRAW: BOOT SCREEN
// ===================================================

void drawBootScreen() {
  tft.fillScreen(COL_BG);
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(4);
  tft.setCursor(88, 80);
  tft.print("BELLA");
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setTextSize(1);
  tft.setCursor(100, 130);
  tft.print("Your AI Companion");
  tft.setCursor(128, 220);
  tft.print("v0.8.3");
}

// ===================================================
//  DRAW: STATUS BAR
// ===================================================

void drawStatusBar(const char* title) {
  tft.fillRect(0, 0, 320, 24, COL_BAR_BG);
  tft.setTextColor(COL_TEXT, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(6, 8);
  if (ntpSynced) {
    struct tm timeinfo;
    if (getLocalTime(&timeinfo, 0)) {
      char timeBuf[6];
      strftime(timeBuf, sizeof(timeBuf), "%H:%M", &timeinfo);
      tft.print(timeBuf);
    } else tft.print("--:--");
  } else tft.print("--:--");

  tft.setTextColor(COL_ACCENT, COL_BAR_BG);
  int titleLen = strlen(title);
  int titleX = (320 - (titleLen * 6)) / 2;
  tft.setCursor(titleX, 8);
  tft.print(title);

  // Battery icon (real ADC reading via GPIO 4 divider)
  int bx = 284, by = 6;
  tft.drawRect(bx, by, 20, 12, COL_TEXT_DIM);
  tft.fillRect(bx + 20, by + 3, 3, 6, COL_TEXT_DIM);
  if (batteryPercent < 0) {
    tft.fillRect(bx + 2, by + 2, 14, 8, COL_TEXT_DIM);  // unknown — grey fill
  } else {
    uint16_t fillColor = batteryPercent > 50 ? COL_ICON_OK :
                         batteryPercent > 20 ? COL_BATTERY : COL_ICON_BAD;
    int fillWidth = map(batteryPercent, 0, 100, 0, 14);
    if (fillWidth > 0) tft.fillRect(bx + 2, by + 2, fillWidth, 8, fillColor);
  }

  // WiFi indicator
  uint16_t wifiColor = wifiConnected ? COL_ICON_OK : COL_ICON_BAD;
  tft.fillCircle(270, 12, 5, wifiColor);
  tft.setTextColor(COL_TEXT, wifiColor);
  tft.setCursor(267, 9);
  tft.print("W");

  // SD indicator
  uint16_t sdColor = sdMounted ? COL_ICON_OK : COL_ICON_BAD;
  tft.fillCircle(254, 12, 5, sdColor);
  tft.setTextColor(COL_TEXT, sdColor);
  tft.setCursor(251, 9);
  tft.print("S");

  // Server indicator
  uint16_t srvColor = lastHeartbeatOk ? COL_ICON_OK : COL_ICON_BAD;
  tft.fillCircle(238, 12, 5, srvColor);
  tft.setTextColor(COL_TEXT, srvColor);
  tft.setCursor(236, 9);
  tft.print("B");
}

// ===================================================
//  DRAW: CLOCK HOME SCREEN
// ===================================================

void drawClockScreen() {
  // Draw wallpaper or solid background
  if (hasWallpaper && sdMounted) {
    uint8_t* wpBuf = nullptr;
    File f = SD.open("/bella/wallpaper.jpg", FILE_READ);
    if (f) {
      size_t sz = f.size();
      if (psramFound()) wpBuf = (uint8_t*)ps_malloc(sz);
      else wpBuf = (uint8_t*)malloc(sz);
      if (wpBuf) {
        f.read(wpBuf, sz);
        f.close();
        TJpgDec.setJpgScale(1);
        TJpgDec.drawJpg(0, 0, wpBuf, sz);
        free(wpBuf);
      } else {
        f.close();
        tft.fillScreen(COL_BG);
      }
    } else {
      tft.fillScreen(COL_BG);
    }
  } else {
    tft.fillScreen(COL_BG);
  }

  // Status bar (drawn on top of wallpaper)
  drawStatusBar("Bella");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  struct tm timeinfo;
  bool hasTime = ntpSynced && getLocalTime(&timeinfo, 0);

  if (hasTime) {
    // Dark backdrop pill behind clock for readability over wallpaper
    if (hasWallpaper) {
      tft.fillRoundRect(55, 42, 210, 60, 8, 0x0000);  // black rounded rect
    }

    // Large time — HH:MM
    char timeBuf[6];
    strftime(timeBuf, sizeof(timeBuf), "%H:%M", &timeinfo);
    tft.setTextColor(COL_TEXT, hasWallpaper ? 0x0000 : COL_BG);
    tft.setTextSize(6);
    tft.setCursor(70, 50);
    tft.print(timeBuf);

    // Day of week
    if (hasWallpaper) {
      tft.fillRoundRect(80, 105, 160, 22, 6, 0x0000);
    }
    char dayBuf[12];
    strftime(dayBuf, sizeof(dayBuf), "%A", &timeinfo);
    tft.setTextColor(COL_ACCENT, hasWallpaper ? 0x0000 : COL_BG);
    tft.setTextSize(2);
    int dayLen = strlen(dayBuf);
    tft.setCursor((320 - dayLen * 12) / 2, 110);
    tft.print(dayBuf);

    // Date
    if (hasWallpaper) {
      tft.fillRoundRect(75, 130, 170, 14, 4, 0x0000);
    }
    char dateBuf[20];
    strftime(dateBuf, sizeof(dateBuf), "%d %B %Y", &timeinfo);
    tft.setTextColor(COL_TEXT_DIM, hasWallpaper ? 0x0000 : COL_BG);
    tft.setTextSize(1);
    int dateLen = strlen(dateBuf);
    tft.setCursor((320 - dateLen * 6) / 2, 135);
    tft.print(dateBuf);

    lastDisplayedMinute = timeinfo.tm_min;
  } else {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setTextSize(3);
    tft.setCursor(85, 70);
    tft.print("--:--");
    tft.setTextSize(1);
    tft.setCursor(95, 110);
    tft.print("Waiting for time sync...");
  }

  // Connection status line
  int sy = 158;
  tft.setTextSize(1);
  uint16_t stBg = hasWallpaper ? 0x0000 : COL_BG;
  if (hasWallpaper) tft.fillRoundRect(70, sy - 2, 180, 14, 4, 0x0000);
  if (wifiConnected && lastHeartbeatOk) {
    tft.setTextColor(COL_ICON_OK, stBg);
    tft.setCursor(110, sy);
    tft.print("Server connected");
  } else if (wifiConnected) {
    tft.setTextColor(COL_BATTERY, stBg);
    tft.setCursor(90, sy);
    tft.print("WiFi OK, server offline");
  } else {
    tft.setTextColor(COL_ICON_BAD, stBg);
    tft.setCursor(100, sy);
    tft.print("WiFi disconnected");
  }

  // Bella prompt
  if (hasWallpaper) tft.fillRoundRect(15, 178, 290, 28, 6, 0x0000);
  tft.setTextColor(COL_ACCENT, hasWallpaper ? 0x0000 : COL_BG);
  tft.setTextSize(2);
  tft.setCursor(28, 185);
  tft.print("Press BELLA to talk");

  // Bottom hint bar
  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(90, 226);
  tft.print("RIGHT: Open Apps");
}

// Check if clock minute changed — if so, trigger partial redraw
void clockMinuteCheck() {
  if (currentScreen != SCREEN_CLOCK) return;
  if (!ntpSynced) return;

  struct tm timeinfo;
  if (!getLocalTime(&timeinfo, 0)) return;

  if (timeinfo.tm_min != lastDisplayedMinute) {
    screenDirty = true;  // full redraw — simpler and avoids partial artifacts
  }
}

// ===================================================
//  DRAW: MENU ITEMS
// ===================================================

void drawMenuItems() {
  MenuDef &menu = menus[curMenuId];
  int startY = 32;
  int itemHeight = 46;
  for (int i = 0; i < VISIBLE_ITEMS && (i + curScroll) < menu.itemCount; i++) {
    int idx = i + curScroll;
    int y = startY + (i * itemHeight);
    if (idx == curIndex) {
      tft.fillRect(0, y, 320, itemHeight - 2, COL_HIGHLIGHT);
      tft.setTextColor(COL_ACCENT, COL_HIGHLIGHT);
      tft.setCursor(8, y + 16);
      tft.setTextSize(2);
      tft.print(">");
    } else {
      tft.fillRect(0, y, 320, itemHeight - 2, COL_BG);
      tft.setTextColor(COL_TEXT, COL_BG);
      tft.setCursor(8, y + 16);
      tft.setTextSize(2);
      tft.print(" ");
    }
    tft.setCursor(28, y + 16);
    tft.setTextSize(2);
    tft.print(menu.items[idx]);
    if (menu.childMenuId[idx] >= 0) {
      tft.setCursor(296, y + 16);
      tft.setTextSize(2);
      tft.setTextColor(COL_TEXT_DIM, (idx == curIndex) ? COL_HIGHLIGHT : COL_BG);
      tft.print(">");
    }
    tft.drawFastHLine(10, y + itemHeight - 2, 300, COL_BAR_BG);
  }
  if (curScroll > 0) {
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setCursor(306, 34);
    tft.setTextSize(1);
    tft.print("^");
  }
  if (curScroll + VISIBLE_ITEMS < menu.itemCount) {
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setCursor(306, 206);
    tft.setTextSize(1);
    tft.print("v");
  }
}

// ===================================================
//  DRAW: MENU SCREEN
// ===================================================

void drawMenuScreen() {
  MenuDef &menu = menus[curMenuId];
  tft.fillScreen(COL_BG);
  drawStatusBar(menu.title);
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);
  drawMenuItems();
  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(16, 226);
  tft.print("UP/DN:Navigate  RIGHT:Open  LEFT/HOME:Back");
}

// ===================================================
//  DRAW: LEAF SCREEN
// ===================================================

void drawLeafScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar(leafTitle.c_str());
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(2);
  int tx = (320 - (leafTitle.length() * 12)) / 2;
  tft.setCursor(tx, 50);
  tft.print(leafTitle);
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setTextSize(1);
  tft.setCursor(80, 90);
  tft.print(leafBody);
  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(110, 226);
  tft.print("LEFT: Go Back");
}

// ===================================================
//  DRAW: DEVICE INFO SCREEN
// ===================================================

void drawDeviceInfo() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Device Info");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);
  int y = 36;
  int lineH = 18;
  tft.setTextSize(1);

  auto infoLine = [&](const char* label, const char* value, uint16_t valColor = COL_TEXT) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setCursor(16, y);
    tft.print(label);
    tft.setTextColor(valColor, COL_BG);
    tft.setCursor(120, y);
    tft.print(value);
    y += lineH;
  };

  infoLine("Device:", "Bella Handheld V2");
  infoLine("MCU:", "ESP32-S3-WROOM-2");
  infoLine("Display:", "ILI9341 320x240");
  infoLine("Firmware:", "v0.8.3");
  infoLine("Mic:", "INMP441 I2S", COL_ICON_OK);

  if (wifiConnected) {
    infoLine("WiFi:", WiFi.SSID().c_str(), COL_ICON_OK);
    String rssi = String(WiFi.RSSI()) + " dBm";
    infoLine("Signal:", rssi.c_str());
    infoLine("IP:", WiFi.localIP().toString().c_str());
  } else {
    infoLine("WiFi:", "Not Connected", COL_ICON_BAD);
  }

  if (lastHeartbeatOk) infoLine("Server:", "Connected (Funnel)", COL_ICON_OK);
  else infoLine("Server:", wifiConnected ? "Failed" : "Offline", COL_ICON_BAD);

  y += 4;
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setCursor(16, y);
  tft.print("--- Storage ---");
  y += lineH;

  if (sdMounted) {
    infoLine("SD Card:", "Mounted", COL_ICON_OK);
    char sizeBuf[20];
    sprintf(sizeBuf, "%.1f GB", sdTotalBytes / (1024.0 * 1024.0 * 1024.0));
    infoLine("Total:", sizeBuf);
  } else {
    infoLine("SD Card:", "Not Found", COL_ICON_BAD);
  }

  char ramBuf[20];
  sprintf(ramBuf, "%d bytes", (int)ESP.getFreeHeap());
  infoLine("Free RAM:", ramBuf);

  if (psramFound()) {
    char psramBuf[20];
    sprintf(psramBuf, "%d KB", (int)(ESP.getFreePsram() / 1024));
    infoLine("Free PSRAM:", psramBuf);
  }

  y += 4;
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setCursor(16, y);
  tft.print("--- Battery ---");
  y += lineH;
  if (batteryPercent >= 0) {
    char battBuf[20];
    sprintf(battBuf, "%d%% (%.2fV)", batteryPercent, batteryVoltage);
    uint16_t battColor = batteryPercent > 50 ? COL_ICON_OK : batteryPercent > 20 ? COL_BATTERY : COL_ICON_BAD;
    infoLine("Level:", battBuf, battColor);
  } else {
    infoLine("Level:", "Reading...");
  }

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(110, 226);
  tft.print("LEFT: Go Back");
}

// ===================================================
//  DRAW: WIFI / DISPLAY / ABOUT SETTINGS SCREENS
// ===================================================

void drawWifiInfo() {
  tft.fillScreen(COL_BG);
  drawStatusBar("WiFi");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);
  int y = 36;
  int lineH = 18;
  tft.setTextSize(1);

  auto infoLine = [&](const char* label, const char* value, uint16_t valColor = COL_TEXT) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setCursor(16, y);
    tft.print(label);
    tft.setTextColor(valColor, COL_BG);
    tft.setCursor(120, y);
    tft.print(value);
    y += lineH;
  };

  if (wifiConnected) {
    infoLine("Status:", "Connected", COL_ICON_OK);
    infoLine("SSID:", WiFi.SSID().c_str());
    String rssi = String(WiFi.RSSI()) + " dBm";
    infoLine("Signal:", rssi.c_str());
    infoLine("IP:", WiFi.localIP().toString().c_str());
    infoLine("MAC:", WiFi.macAddress().c_str());
    infoLine("Gateway:", WiFi.gatewayIP().toString().c_str());
  } else {
    infoLine("Status:", "Not Connected", COL_ICON_BAD);
  }

  y += 4;
  if (lastHeartbeatOk) infoLine("Server:", "Reachable (Funnel)", COL_ICON_OK);
  else infoLine("Server:", wifiConnected ? "Unreachable" : "Offline", COL_ICON_BAD);

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(110, 226);
  tft.print("LEFT: Go Back");
}

void drawDisplayInfo() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Display");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);
  int y = 36;
  int lineH = 18;
  tft.setTextSize(1);

  auto infoLine = [&](const char* label, const char* value, uint16_t valColor = COL_TEXT) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setCursor(16, y);
    tft.print(label);
    tft.setTextColor(valColor, COL_BG);
    tft.setCursor(120, y);
    tft.print(value);
    y += lineH;
  };

  infoLine("Panel:", "ILI9341 TFT");
  infoLine("Resolution:", "320x240");
  infoLine("Rotation:", "Landscape");
  infoLine("Touch:", "Resistive (shared pins)");
  infoLine("Sleep State:", displayAsleep ? "Asleep" : "Awake",
            displayAsleep ? COL_ICON_BAD : COL_ICON_OK);

  y += 8;
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setCursor(16, y);
  tft.print("--- Power Saving ---");
  y += lineH;
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setCursor(16, y);
  tft.print("Hold HOME 5s to sleep");
  y += lineH;
  tft.setCursor(16, y);
  tft.print("Press any button to wake");

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(110, 226);
  tft.print("LEFT: Go Back");
}

void drawAboutScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("About");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);
  int y = 40;
  int lineH = 20;
  tft.setTextSize(1);

  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setCursor(16, y);
  tft.print("Bella Handheld");
  y += lineH + 4;

  auto infoLine = [&](const char* label, const char* value) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setCursor(16, y);
    tft.print(label);
    tft.setTextColor(COL_TEXT, COL_BG);
    tft.setCursor(120, y);
    tft.print(value);
    y += lineH;
  };

  infoLine("Firmware:", "v0.8.3");
  infoLine("MCU:", "ESP32-S3-WROOM-2");
  infoLine("Owner:", "Arush Saini");
  infoLine("Server:", "Bella (FastAPI)");

  y += 8;
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setCursor(16, y);
  tft.print("Part of the Bella AI ecosystem");

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(110, 226);
  tft.print("LEFT: Go Back");
}

// ===================================================
// ============ DRAW: FILES SCREEN ============

// ===================================================
//  DRAW: FILES SCREEN
// ===================================================

void drawFilesScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Files");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  if (!fileListLoaded) {
    if (fileListError.length() > 0) {
      tft.setTextColor(COL_ICON_BAD, COL_BG);
      tft.setTextSize(1);
      tft.setCursor(40, 100);
      tft.print("Error: ");
      tft.print(fileListError);
      tft.setCursor(40, 120);
      tft.setTextColor(COL_TEXT_DIM, COL_BG);
      tft.print("Press RIGHT to retry");
    } else {
      tft.setTextColor(COL_ACCENT, COL_BG);
      tft.setTextSize(2);
      tft.setCursor(80, 110);
      tft.print("Loading...");
    }
  } else if (serverFileCount == 0) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setTextSize(1);
    tft.setCursor(70, 100);
    tft.print("No files on server.");
    tft.setCursor(40, 120);
    tft.print("Upload via Bella Desktop App.");
  } else {
    int startY = 30;
    int itemH = 42;
    for (int i = 0; i < VISIBLE_ITEMS && (i + fileScroll) < serverFileCount; i++) {
      int idx = i + fileScroll;
      int y = startY + (i * itemH);
      uint16_t bgCol = (idx == fileIndex) ? COL_HIGHLIGHT : COL_BG;
      tft.fillRect(0, y, 320, itemH - 2, bgCol);

      tft.setTextSize(1);
      if (serverFiles[idx].isImage) {
        tft.setTextColor(COL_ACCENT, bgCol);
        tft.setCursor(6, y + 10);
        tft.print("[IMG]");
      } else {
        tft.setTextColor(COL_TEXT_DIM, bgCol);
        tft.setCursor(6, y + 10);
        tft.print("[DOC]");
      }

      String dispName = serverFiles[idx].name;
      if (dispName.length() > 38) dispName = dispName.substring(0, 35) + "...";
      tft.setTextColor((idx == fileIndex) ? COL_ACCENT : COL_TEXT, bgCol);
      tft.setTextSize(1);
      tft.setCursor(38, y + 6);
      tft.print(dispName);

      tft.setTextColor(COL_TEXT_DIM, bgCol);
      tft.setCursor(38, y + 22);
      tft.print(formatSize(serverFiles[idx].size));

      if (idx == fileIndex) {
        tft.setTextColor(COL_ACCENT, bgCol);
        tft.setCursor(300, y + 10);
        tft.setTextSize(2);
        tft.print(">");
      }
      tft.drawFastHLine(6, y + itemH - 2, 308, COL_BAR_BG);
    }
    if (fileScroll > 0) {
      tft.setTextColor(COL_ACCENT, COL_BG);
      tft.setCursor(306, 32); tft.setTextSize(1); tft.print("^");
    }
    if (fileScroll + VISIBLE_ITEMS < serverFileCount) {
      tft.setTextColor(COL_ACCENT, COL_BG);
      tft.setCursor(306, 198); tft.setTextSize(1); tft.print("v");
    }
  }

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  if (serverFileCount > 0) {
    tft.setCursor(10, 226);
    tft.printf("UP/DN:Scroll  SEL:Open  LEFT:Back  [%d]", serverFileCount);
  } else {
    tft.setCursor(110, 226);
    tft.print("LEFT: Go Back");
  }
}

// ===================================================
//  DRAW: FILE INFO SCREEN
// ===================================================

void drawFileInfoScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("File Info");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setTextSize(1);
  tft.setCursor(16, 45);
  tft.print("Filename:");

  tft.setTextColor(COL_TEXT, COL_BG);
  String name = viewingFileName;
  int charsPerLine = 48;
  int y = 60;
  while (name.length() > 0) {
    String line = name.substring(0, min((int)name.length(), charsPerLine));
    tft.setCursor(16, y);
    tft.print(line);
    name = name.substring(line.length());
    y += 14;
  }

  for (int i = 0; i < serverFileCount; i++) {
    if (serverFiles[i].name == viewingFileName) {
      y += 10;
      tft.setTextColor(COL_TEXT_DIM, COL_BG);
      tft.setCursor(16, y);
      tft.print("Size: ");
      tft.setTextColor(COL_TEXT, COL_BG);
      tft.print(formatSize(serverFiles[i].size));
      break;
    }
  }

  y += 30;
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setCursor(30, y);
  tft.print("View this file on Bella Desktop");

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(110, 226);
  tft.print("LEFT: Go Back");
}

// ===================================================
//  DRAW: BELLA RECORDING SCREEN
// ===================================================

void drawBellaRecordScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Bella");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  // Recording indicator dot
  tft.fillCircle(130, 58, 6, COL_REC_RED);
  tft.setTextColor(COL_REC_RED, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(145, 50);
  tft.print("REC");

  // Duration
  unsigned long elapsed = (millis() - recordStartTime) / 1000;
  char durBuf[10];
  sprintf(durBuf, "%02lu:%02lu", elapsed / 60, elapsed % 60);
  tft.setTextColor(COL_TEXT, COL_BG);
  tft.setTextSize(3);
  tft.setCursor(110, 85);
  tft.print(durBuf);

  // Audio level bar background
  tft.fillRect(40, 130, 240, 20, COL_BAR_BG);

  // Audio level bar fill
  int barWidth = map(constrain(currentAudioLevel, 0, 100), 0, 100, 0, 236);
  uint16_t barColor = currentAudioLevel > 80 ? COL_REC_RED :
                      currentAudioLevel > 40 ? COL_BATTERY : COL_MIC_BLUE;
  if (barWidth > 0) {
    tft.fillRect(42, 132, barWidth, 16, barColor);
  }

  // Max time indicator
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setTextSize(1);
  tft.setCursor(115, 160);
  tft.printf("Max: %d seconds", MAX_RECORD_SECONDS);

  // Instructions
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(10, 185);
  tft.print("Press BELLA to send");

  // Bottom bar
  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(100, 226);
  tft.print("HOME: Cancel");
}

// Partial update — only the changing parts (level bar + duration)
void updateRecordingDisplay() {
  // Duration
  unsigned long elapsed = (millis() - recordStartTime) / 1000;
  char durBuf[10];
  sprintf(durBuf, "%02lu:%02lu", elapsed / 60, elapsed % 60);
  tft.fillRect(110, 85, 120, 30, COL_BG);
  tft.setTextColor(COL_TEXT, COL_BG);
  tft.setTextSize(3);
  tft.setCursor(110, 85);
  tft.print(durBuf);

  // Blinking REC dot
  bool blink = ((millis() / 500) % 2) == 0;
  tft.fillCircle(130, 58, 6, blink ? COL_REC_RED : COL_BG);

  // Audio level bar
  tft.fillRect(40, 130, 240, 20, COL_BAR_BG);
  int barWidth = map(constrain(currentAudioLevel, 0, 100), 0, 100, 0, 236);
  uint16_t barColor = currentAudioLevel > 80 ? COL_REC_RED :
                      currentAudioLevel > 40 ? COL_BATTERY : COL_MIC_BLUE;
  if (barWidth > 0) {
    tft.fillRect(42, 132, barWidth, 16, barColor);
  }
}

// ===================================================
//  DRAW: BELLA PROCESSING SCREEN
// ===================================================

void drawBellaProcessScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Bella");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  // Animated dots will be handled by partial update
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(70, 80);
  tft.print("Processing...");

  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setTextSize(1);

  float durationSec = recordedSamples / (float)SAMPLE_RATE;
  tft.setCursor(90, 120);
  tft.printf("Audio: %.1f seconds", durationSec);

  tft.setCursor(70, 140);
  tft.print("Sending to server for Whisper...");

  tft.setCursor(85, 170);
  tft.print("This may take a moment.");

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(100, 226);
  tft.print("Please wait...");
}

// ===================================================
//  DRAW: BELLA RESPONSE SCREEN
// ===================================================

void drawBellaResponseScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Bella");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  int y = 30 - responseScrollY;

  // "You said:" section
  if (bellaTranscription.length() > 0) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setTextSize(1);
    if (y >= 24 && y < 220) {
      tft.setCursor(10, y);
      tft.print("You said:");
    }
    y += 14;

    y = drawWrappedText(bellaTranscription, 10, y, 300, COL_ACCENT, COL_BG, 1);
    y += 8;

    // Divider
    if (y >= 24 && y < 220) {
      tft.drawFastHLine(10, y, 300, COL_TEXT_DIM);
    }
    y += 8;
  }

  // "Bella:" section
  if (y >= 24 && y < 220) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setTextSize(1);
    tft.setCursor(10, y);
    tft.print("Bella:");
  }
  y += 14;

  int endY = drawWrappedText(bellaResponse, 10, y, 300, COL_TEXT, COL_BG, 1);

  // Calculate max scroll
  int totalContentHeight = endY + responseScrollY - 30;
  int visibleHeight = 190;  // 220 - 30
  responseMaxScroll = max(0, totalContentHeight - visibleHeight);

  // Scroll indicators
  if (responseScrollY > 0) {
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setCursor(306, 32); tft.setTextSize(1); tft.print("^");
  }
  if (responseScrollY < responseMaxScroll) {
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setCursor(306, 208); tft.setTextSize(1); tft.print("v");
  }

  // Bottom bar
  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  if (responseMaxScroll > 0) {
    tft.setCursor(30, 226);
    tft.print("UP/DN:Scroll  HOME:Done  BELLA:New");
  } else {
    tft.setCursor(55, 226);
    tft.print("HOME:Done  BELLA:Ask again");
  }
}

// ===================================================
//  DRAW: GRID APP LAUNCHER
// ===================================================

void drawGridScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Apps");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  int cellW = 106;   // 320 / 3
  int cellH = 58;    // fits 3 rows in ~183px
  int startY = 30;
  int iconSize = 32;

  for (int i = 0; i < GRID_ITEMS; i++) {
    int col = i % GRID_COLS;
    int row = i / GRID_COLS;
    int cx = col * cellW + cellW / 2;  // center X of cell
    int cy = startY + row * cellH + 4; // top of icon area

    // Icon background (rounded rect)
    int iconX = cx - iconSize / 2;
    int iconY = cy;
    bool selected = (i == gridIndex);

    if (selected) {
      // Selection highlight
      tft.fillRoundRect(iconX - 4, iconY - 4, iconSize + 8, iconSize + 8, 8, COL_HIGHLIGHT);
      tft.drawRoundRect(iconX - 4, iconY - 4, iconSize + 8, iconSize + 8, 8, COL_ACCENT);
    }

    tft.fillRoundRect(iconX, iconY, iconSize, iconSize, 6, gridItems[i].color);

    // Icon letter
    tft.setTextColor(COL_TEXT, gridItems[i].color);
    tft.setTextSize(2);
    int letterX = cx - 6;
    int letterY = cy + 8;
    tft.setCursor(letterX, letterY);
    tft.print(gridItems[i].icon);

    // Label below icon
    tft.setTextSize(1);
    int labelLen = strlen(gridItems[i].label);
    int labelX = cx - (labelLen * 6) / 2;
    tft.setTextColor(selected ? COL_ACCENT : COL_TEXT_DIM, COL_BG);
    tft.setCursor(labelX, cy + iconSize + 4);
    tft.print(gridItems[i].label);
  }

  // Bottom bar
  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(20, 226);
  tft.print("Navigate + BELLA:Select  HOME:Back");
}

// ===================================================
//  FETCH: EMAILS
// ===================================================

void fetchEmails() {
  emailsLoaded = false;
  emailError = "";
  emailCount = 0;

  if (WiFi.status() != WL_CONNECTED) {
    emailError = "WiFi not connected";
    return;
  }

  // Show loading
  tft.fillRect(0, 30, 320, 180, COL_BG);
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(80, 110);
  tft.print("Loading...");

  // Sync first
  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String syncUrl = String(SERVER_FUNNEL) + "/email/sync";
  http.begin(secClient, syncUrl);
  http.setTimeout(20000);
  http.addHeader("Content-Type", "application/json");
  http.POST("{\"account\":\"personal\",\"max_results\":10}");
  http.end();

  // Fetch important emails
  String url = String(SERVER_FUNNEL) + "/email/list?category=important&limit=10";
  http.begin(secClient, url);
  http.setTimeout(10000);
  int code = http.GET();
  if (code != 200) {
    emailError = "Server error: " + String(code);
    http.end();
    return;
  }

  String payload = http.getString();
  http.end();

  JsonDocument doc;
  if (deserializeJson(doc, payload)) {
    emailError = "JSON parse error";
    return;
  }

  JsonArray emailArr = doc["emails"];
  emailCount = 0;
  for (JsonObject em : emailArr) {
    if (emailCount >= MAX_EMAILS) break;
    emails[emailCount].id = em["id"] | 0;
    emails[emailCount].subject = em["subject"].as<String>();
    emails[emailCount].purpose = em["purpose"].as<String>();
    emails[emailCount].follow_up = em["follow_up"].as<String>();
    emails[emailCount].from_name = em["from_name"].as<String>();
    emailCount++;
  }

  emailsLoaded = true;
  emailIndex = 0;
  emailScroll = 0;
  Serial.printf("Email: loaded %d important emails\n", emailCount);
}

// ===================================================
//  DRAW: EMAIL LIST
// ===================================================

void drawEmailListScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Email");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  if (!emailsLoaded) {
    if (emailError.length() > 0) {
      tft.setTextColor(COL_ICON_BAD, COL_BG);
      tft.setTextSize(1);
      tft.setCursor(40, 100);
      tft.print("Error: ");
      tft.print(emailError);
    } else {
      tft.setTextColor(COL_ACCENT, COL_BG);
      tft.setTextSize(2);
      tft.setCursor(80, 110);
      tft.print("Loading...");
    }
  } else if (emailCount == 0) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setTextSize(1);
    tft.setCursor(70, 100);
    tft.print("No important emails.");
  } else {
    int startY = 30;
    int itemH = 46;
    for (int i = 0; i < VISIBLE_ITEMS && (i + emailScroll) < emailCount; i++) {
      int idx = i + emailScroll;
      int y = startY + (i * itemH);
      uint16_t bgCol = (idx == emailIndex) ? COL_HIGHLIGHT : COL_BG;
      tft.fillRect(0, y, 320, itemH - 2, bgCol);

      // Subject (truncated)
      String subj = emails[idx].subject;
      if (subj.length() > 40) subj = subj.substring(0, 37) + "...";
      tft.setTextColor((idx == emailIndex) ? COL_ACCENT : COL_TEXT, bgCol);
      tft.setTextSize(1);
      tft.setCursor(8, y + 6);
      tft.print(subj);

      // Purpose/summary
      String purp = emails[idx].purpose;
      if (purp.length() > 48) purp = purp.substring(0, 45) + "...";
      tft.setTextColor(COL_TEXT_DIM, bgCol);
      tft.setCursor(8, y + 20);
      tft.print(purp);

      // From name (right side)
      String from = emails[idx].from_name;
      if (from.length() > 12) from = from.substring(0, 10) + "..";
      tft.setTextColor(COL_TEXT_DIM, bgCol);
      int fromX = 320 - (from.length() * 6) - 6;
      tft.setCursor(fromX, y + 34);
      tft.print(from);

      tft.drawFastHLine(6, y + itemH - 2, 308, COL_BAR_BG);
    }
  }

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(20, 226);
  tft.print("UP/DN:Scroll  BELLA:Open  HOME:Back");
}

// ===================================================
//  DRAW: EMAIL DETAIL
// ===================================================

void drawEmailDetailScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Email");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  if (viewingEmailIdx < 0 || viewingEmailIdx >= emailCount) return;
  EmailItem& em = emails[viewingEmailIdx];

  int y = 32;

  // From
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setTextSize(1);
  tft.setCursor(8, y);
  tft.print("From: ");
  tft.setTextColor(COL_TEXT, COL_BG);
  tft.print(em.from_name.c_str());
  y += 16;

  // Subject
  tft.setTextColor(COL_ACCENT, COL_BG);
  y = drawWrappedText(em.subject, 8, y, 304, COL_ACCENT, COL_BG, 1);
  y += 10;

  // Divider
  tft.drawFastHLine(8, y, 304, COL_TEXT_DIM);
  y += 8;

  // Purpose
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setCursor(8, y);
  tft.print("Summary:");
  y += 14;
  y = drawWrappedText(em.purpose, 8, y, 304, COL_TEXT, COL_BG, 1);
  y += 12;

  // Follow up
  tft.setTextColor(COL_TEXT_DIM, COL_BG);
  tft.setCursor(8, y);
  tft.print("Action:");
  y += 14;
  y = drawWrappedText(em.follow_up, 8, y, 304, COL_GRID_EMAIL, COL_BG, 1);

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(110, 226);
  tft.print("HOME: Go Back");
}

// ===================================================
//  FETCH: NOTES
// ===================================================

void fetchNotes() {
  notesLoaded = false;
  notesError = "";
  noteCount = 0;

  if (WiFi.status() != WL_CONNECTED) {
    notesError = "WiFi not connected";
    return;
  }

  tft.fillRect(0, 30, 320, 180, COL_BG);
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(80, 110);
  tft.print("Loading...");

  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/notes/?limit=10";
  http.begin(secClient, url);
  http.setTimeout(10000);

  int code = http.GET();
  if (code != 200) {
    notesError = "Server error: " + String(code);
    http.end();
    return;
  }

  String payload = http.getString();
  http.end();

  JsonDocument doc;
  if (deserializeJson(doc, payload)) {
    notesError = "JSON parse error";
    return;
  }

  JsonArray noteArr = doc["notes"];
  noteCount = 0;
  for (JsonObject n : noteArr) {
    if (noteCount >= MAX_NOTES) break;
    notes[noteCount].id = n["id"] | 0;
    notes[noteCount].title = n["title"].as<String>();
    notes[noteCount].body = n["body"].as<String>();
    noteCount++;
  }

  notesLoaded = true;
  noteIndex = 0;
  noteScroll = 0;
  Serial.printf("Notes: loaded %d notes\n", noteCount);
}

// ===================================================
//  DRAW: NOTES LIST
// ===================================================

void drawNotesListScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Notes");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  int listStartY = 30;

  // Queue status rows (compact, shown above the real notes list)
  if (noteQueueCount > 0) {
    int rowH = 20;
    int maxQueueRows = min(noteQueueCount, 2);  // keep room for real notes below
    for (int i = 0; i < maxQueueRows; i++) {
      int y = listStartY + (i * rowH);
      bool isActive = (i == 0 && uploadInProgress);
      tft.fillRect(0, y, 320, rowH - 1, 0x2104);  // dark amber-ish background
      tft.setTextColor(isActive ? COL_ACCENT : COL_BATTERY, 0x2104);
      tft.setTextSize(1);
      tft.setCursor(8, y + 6);
      tft.print(isActive ? "Uploading... " : "Queued: ");
      tft.print("Note recorded");
    }
    listStartY += maxQueueRows * rowH + 4;
    if (noteQueueCount > maxQueueRows) {
      tft.setTextColor(COL_TEXT_DIM, COL_BG);
      tft.setCursor(8, listStartY - 12);
      tft.printf("+%d more queued", noteQueueCount - maxQueueRows);
    }
  }

  if (!notesLoaded) {
    if (notesError.length() > 0) {
      tft.setTextColor(COL_ICON_BAD, COL_BG);
      tft.setTextSize(1);
      tft.setCursor(40, 100);
      tft.print("Error: ");
      tft.print(notesError);
    } else {
      tft.setTextColor(COL_ACCENT, COL_BG);
      tft.setTextSize(2);
      tft.setCursor(80, 110);
      tft.print("Loading...");
    }
  } else if (noteCount == 0) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setTextSize(1);
    tft.setCursor(90, 100);
    tft.print("No notes yet.");
    tft.setCursor(50, 120);
    tft.print("Press BELLA to record a new note.");
  } else {
    int itemH = 44;
    int visibleSlots = max(1, (218 - listStartY) / itemH);
    for (int i = 0; i < visibleSlots && (i + noteScroll) < noteCount; i++) {
      int idx = i + noteScroll;
      int y = listStartY + (i * itemH);
      uint16_t bgCol = (idx == noteIndex) ? COL_HIGHLIGHT : COL_BG;
      tft.fillRect(0, y, 320, itemH - 2, bgCol);

      // Title
      String title = notes[idx].title;
      if (title.length() > 42) title = title.substring(0, 39) + "...";
      tft.setTextColor((idx == noteIndex) ? COL_ACCENT : COL_TEXT, bgCol);
      tft.setTextSize(1);
      tft.setCursor(8, y + 6);
      tft.print(title);

      // Body preview
      String preview = notes[idx].body;
      preview.replace("\n", " ");
      if (preview.length() > 48) preview = preview.substring(0, 45) + "...";
      tft.setTextColor(COL_TEXT_DIM, bgCol);
      tft.setCursor(8, y + 22);
      tft.print(preview);

      tft.drawFastHLine(6, y + itemH - 2, 308, COL_BAR_BG);
    }
  }

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(8, 226);
  tft.print("UP/DN:Scroll  BELLA:Record  HOME:Back");
}

// ===================================================
//  DRAW: NOTE DETAIL (scrollable — for long notes)
// ===================================================

void drawNoteDetailScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Note");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  int y = 32 - noteDetailScrollY;

  if (y >= 24 && y < 220) {
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setTextSize(1);
    tft.setCursor(8, y);
    tft.print(leafTitle);
  }
  y += 16;

  int endY = drawWrappedText(leafBody, 8, y, 304, COL_TEXT, COL_BG, 1);

  int totalContentHeight = endY + noteDetailScrollY - 32;
  int visibleHeight = 188;
  noteDetailMaxScroll = max(0, totalContentHeight - visibleHeight);

  if (noteDetailScrollY > 0) {
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setCursor(306, 32); tft.setTextSize(1); tft.print("^");
  }
  if (noteDetailScrollY < noteDetailMaxScroll) {
    tft.setTextColor(COL_ACCENT, COL_BG);
    tft.setCursor(306, 208); tft.setTextSize(1); tft.print("v");
  }

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  if (noteDetailMaxScroll > 0) {
    tft.setCursor(60, 226);
    tft.print("UP/DN:Scroll  LEFT/HOME:Back");
  } else {
    tft.setCursor(110, 226);
    tft.print("LEFT: Go Back");
  }
}

// ===================================================
//  DRAW: NOTES ACCURACY PICKER
// ===================================================

void drawNotesAccuracyScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("New Note");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  tft.setTextColor(COL_TEXT, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(30, 40);
  tft.print("Select Accuracy:");

  // Basic option
  bool basicSel = (noteAccuracy == "basic");
  int basicY = 80;
  tft.fillRoundRect(20, basicY, 280, 50, 8, basicSel ? COL_HIGHLIGHT : COL_BAR_BG);
  if (basicSel) tft.drawRoundRect(20, basicY, 280, 50, 8, COL_ACCENT);
  tft.setTextColor(basicSel ? COL_ACCENT : COL_TEXT, basicSel ? COL_HIGHLIGHT : COL_BAR_BG);
  tft.setTextSize(2);
  tft.setCursor(40, basicY + 8);
  tft.print("Basic");
  tft.setTextColor(COL_TEXT_DIM, basicSel ? COL_HIGHLIGHT : COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(40, basicY + 30);
  tft.print("Fast, good for quick notes");

  // Extreme option
  bool extremeSel = (noteAccuracy == "extreme");
  int extY = 145;
  tft.fillRoundRect(20, extY, 280, 50, 8, extremeSel ? COL_HIGHLIGHT : COL_BAR_BG);
  if (extremeSel) tft.drawRoundRect(20, extY, 280, 50, 8, COL_ACCENT);
  tft.setTextColor(extremeSel ? COL_ACCENT : COL_TEXT, extremeSel ? COL_HIGHLIGHT : COL_BAR_BG);
  tft.setTextSize(2);
  tft.setCursor(40, extY + 8);
  tft.print("Extreme");
  tft.setTextColor(COL_TEXT_DIM, extremeSel ? COL_HIGHLIGHT : COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(40, extY + 30);
  tft.print("Slow, high accuracy for lectures");

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(10, 226);
  tft.print("UP/DN:Choose  BELLA:Start  HOME:Cancel");
}

// ===================================================
//  FETCH: ALARMS
// ===================================================

void fetchAlarms() {
  alarmsLoaded = false;
  alarmsError = "";
  alarmCount = 0;

  if (WiFi.status() != WL_CONNECTED) {
    alarmsError = "WiFi not connected";
    return;
  }

  tft.fillRect(0, 30, 320, 180, COL_BG);
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(80, 110);
  tft.print("Loading...");

  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/alarms/";
  http.begin(secClient, url);
  http.setTimeout(10000);

  int code = http.GET();
  if (code != 200) {
    alarmsError = "Server error: " + String(code);
    http.end();
    return;
  }

  String payload = http.getString();
  http.end();

  JsonDocument doc;
  if (deserializeJson(doc, payload)) {
    alarmsError = "JSON parse error";
    return;
  }

  JsonArray alarmArr = doc["alarms"];
  alarmCount = 0;
  for (JsonObject a : alarmArr) {
    if (alarmCount >= MAX_ALARMS) break;
    alarms[alarmCount].id = a["id"] | 0;
    alarms[alarmCount].hour = a["hour"] | 0;
    alarms[alarmCount].minute = a["minute"] | 0;
    alarms[alarmCount].label = a["label"].as<String>();
    alarms[alarmCount].enabled = (a["enabled"] | 1) == 1;
    alarmCount++;
  }

  alarmsLoaded = true;
  alarmIndex = 0;
  alarmScroll = 0;
  Serial.printf("Alarms: loaded %d alarms\n", alarmCount);
}

// ===================================================
//  TOGGLE ALARM ON SERVER
// ===================================================

void toggleAlarmOnServer(int idx) {
  if (idx < 0 || idx >= alarmCount) return;
  if (WiFi.status() != WL_CONNECTED) return;

  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/alarms/" + String(alarms[idx].id) + "/toggle";
  http.begin(secClient, url);
  http.setTimeout(8000);
  int code = http.POST("");
  if (code == 200) {
    alarms[idx].enabled = !alarms[idx].enabled;
    Serial.printf("Alarm %d toggled to %s\n", alarms[idx].id, alarms[idx].enabled ? "ON" : "OFF");
  }
  http.end();
}

// ===================================================
//  DRAW: ALARMS LIST
// ===================================================

void drawAlarmsListScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Alarms");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  if (!alarmsLoaded) {
    if (alarmsError.length() > 0) {
      tft.setTextColor(COL_ICON_BAD, COL_BG);
      tft.setTextSize(1);
      tft.setCursor(40, 100);
      tft.print("Error: ");
      tft.print(alarmsError);
    } else {
      tft.setTextColor(COL_ACCENT, COL_BG);
      tft.setTextSize(2);
      tft.setCursor(80, 110);
      tft.print("Loading...");
    }
  } else if (alarmCount == 0) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setTextSize(1);
    tft.setCursor(70, 100);
    tft.print("No alarms set.");
    tft.setCursor(40, 120);
    tft.print("Create alarms via Bella Chat.");
  } else {
    int startY = 30;
    int itemH = 46;
    for (int i = 0; i < VISIBLE_ITEMS && (i + alarmScroll) < alarmCount; i++) {
      int idx = i + alarmScroll;
      int y = startY + (i * itemH);
      uint16_t bgCol = (idx == alarmIndex) ? COL_HIGHLIGHT : COL_BG;
      tft.fillRect(0, y, 320, itemH - 2, bgCol);

      // Time HH:MM
      char timeBuf[6];
      sprintf(timeBuf, "%02d:%02d", alarms[idx].hour, alarms[idx].minute);
      tft.setTextColor((idx == alarmIndex) ? COL_ACCENT : COL_TEXT, bgCol);
      tft.setTextSize(2);
      tft.setCursor(12, y + 6);
      tft.print(timeBuf);

      // Label
      String lbl = alarms[idx].label;
      if (lbl.length() > 20) lbl = lbl.substring(0, 17) + "...";
      tft.setTextColor(COL_TEXT_DIM, bgCol);
      tft.setTextSize(1);
      tft.setCursor(12, y + 30);
      tft.print(lbl);

      // ON/OFF indicator
      uint16_t toggleCol = alarms[idx].enabled ? COL_ICON_OK : COL_ICON_BAD;
      tft.fillRoundRect(260, y + 8, 48, 24, 6, toggleCol);
      tft.setTextColor(COL_TEXT, toggleCol);
      tft.setTextSize(1);
      tft.setCursor(270, y + 14);
      tft.print(alarms[idx].enabled ? "ON" : "OFF");

      tft.drawFastHLine(6, y + itemH - 2, 308, COL_BAR_BG);
    }
  }

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(8, 226);
  tft.print("UP/DN:Scroll  BELLA:Toggle  HOME:Back");
}

// ===================================================
//  FETCH: TASKS
// ===================================================

void fetchTasks() {
  tasksLoaded = false;
  tasksError = "";
  taskCount = 0;

  if (WiFi.status() != WL_CONNECTED) {
    tasksError = "WiFi not connected";
    return;
  }

  tft.fillRect(0, 30, 320, 180, COL_BG);
  tft.setTextColor(COL_ACCENT, COL_BG);
  tft.setTextSize(2);
  tft.setCursor(80, 110);
  tft.print("Loading...");

  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/tasks/?completed=false&limit=10";
  http.begin(secClient, url);
  http.setTimeout(10000);

  int code = http.GET();
  if (code != 200) {
    tasksError = "Server error: " + String(code);
    http.end();
    return;
  }

  String payload = http.getString();
  http.end();

  JsonDocument doc;
  if (deserializeJson(doc, payload)) {
    tasksError = "JSON parse error";
    return;
  }

  JsonArray taskArr = doc["tasks"];
  taskCount = 0;
  for (JsonObject t : taskArr) {
    if (taskCount >= MAX_TASKS) break;
    tasksList[taskCount].id = t["id"] | 0;
    tasksList[taskCount].title = t["title"].as<String>();
    tasksList[taskCount].due_info = t["due_info"].as<String>();
    tasksList[taskCount].completed = (t["completed"] | 0) == 1;
    taskCount++;
  }

  tasksLoaded = true;
  taskIndex = 0;
  taskScroll = 0;
  Serial.printf("Tasks: loaded %d tasks\n", taskCount);
}

// ===================================================
//  MARK TASK COMPLETE ON SERVER
// ===================================================

void completeTaskOnServer(int idx) {
  if (idx < 0 || idx >= taskCount) return;
  if (WiFi.status() != WL_CONNECTED) return;

  WiFiClientSecure secClient;
  secClient.setInsecure();
  HTTPClient http;
  String url = String(SERVER_FUNNEL) + "/tasks/" + String(tasksList[idx].id);
  http.begin(secClient, url);
  http.addHeader("Content-Type", "application/json");
  http.setTimeout(8000);
  String body = "{\"completed\": true}";
  int code = http.sendRequest("PATCH", body);
  if (code == 200) {
    Serial.printf("Task %d marked complete\n", tasksList[idx].id);
    // Remove from local list (list only shows incomplete tasks)
    for (int i = idx + 1; i < taskCount; i++) tasksList[i - 1] = tasksList[i];
    taskCount--;
    if (taskIndex >= taskCount) taskIndex = max(0, taskCount - 1);
  }
  http.end();
}

// ===================================================
//  DRAW: TASKS LIST
// ===================================================

void drawTasksListScreen() {
  tft.fillScreen(COL_BG);
  drawStatusBar("Tasks");
  tft.drawFastHLine(0, 25, 320, COL_TEXT_DIM);

  if (!tasksLoaded) {
    if (tasksError.length() > 0) {
      tft.setTextColor(COL_ICON_BAD, COL_BG);
      tft.setTextSize(1);
      tft.setCursor(40, 100);
      tft.print("Error: ");
      tft.print(tasksError);
    } else {
      tft.setTextColor(COL_ACCENT, COL_BG);
      tft.setTextSize(2);
      tft.setCursor(80, 110);
      tft.print("Loading...");
    }
  } else if (taskCount == 0) {
    tft.setTextColor(COL_TEXT_DIM, COL_BG);
    tft.setTextSize(1);
    tft.setCursor(70, 100);
    tft.print("No pending tasks.");
    tft.setCursor(40, 120);
    tft.print("All caught up!");
  } else {
    int startY = 30;
    int itemH = 46;
    for (int i = 0; i < VISIBLE_ITEMS && (i + taskScroll) < taskCount; i++) {
      int idx = i + taskScroll;
      int y = startY + (i * itemH);
      uint16_t bgCol = (idx == taskIndex) ? COL_HIGHLIGHT : COL_BG;
      tft.fillRect(0, y, 320, itemH - 2, bgCol);

      // Title
      String title = tasksList[idx].title;
      if (title.length() > 40) title = title.substring(0, 37) + "...";
      tft.setTextColor((idx == taskIndex) ? COL_ACCENT : COL_TEXT, bgCol);
      tft.setTextSize(1);
      tft.setCursor(12, y + 8);
      tft.print(title);

      // Due info
      String due = tasksList[idx].due_info;
      if (due.length() > 0) {
        tft.setTextColor(COL_TEXT_DIM, bgCol);
        tft.setCursor(12, y + 24);
        tft.print("Due: ");
        tft.print(due);
      }

      // Checkbox
      tft.drawRoundRect(288, y + 10, 20, 20, 4, COL_TEXT_DIM);

      tft.drawFastHLine(6, y + itemH - 2, 308, COL_BAR_BG);
    }
  }

  tft.fillRect(0, 220, 320, 20, COL_BAR_BG);
  tft.setTextColor(COL_TEXT_DIM, COL_BAR_BG);
  tft.setTextSize(1);
  tft.setCursor(4, 226);
  tft.print("UP/DN:Scroll  BELLA:Complete  HOME:Back");
}

void handleClockInput(String zone) {
  if (zone == "RIGHT") {
    pushNav();
    gridIndex = 0;
    currentScreen = SCREEN_GRID;
    screenDirty = true;
  }
  // Other touches on clock are ignored — BELLA button handles voice
}

void handleMenuInput(String zone) {
  MenuDef &menu = menus[curMenuId];
  if (zone == "UP") {
    if (curIndex > 0) {
      curIndex--;
      if (curIndex < curScroll) curScroll = curIndex;
      screenDirty = true;
    }
  } else if (zone == "DOWN") {
    if (curIndex < menu.itemCount - 1) {
      curIndex++;
      if (curIndex >= curScroll + VISIBLE_ITEMS) curScroll = curIndex - VISIBLE_ITEMS + 1;
      screenDirty = true;
    }
  } else if (zone == "SELECT" || zone == "RIGHT") {
    int childId = menu.childMenuId[curIndex];
    if (childId >= 0) {
      openMenu(childId);
    } else if (childId == LEAF_DEVICE_INFO) {
      pushNav();
      currentScreen = SCREEN_LEAF;
      leafTitle = "Device Info";
      leafBody = "";
      screenDirty = true;
    } else if (childId == LEAF_WIFI_INFO) {
      pushNav();
      currentScreen = SCREEN_LEAF;
      leafTitle = "WiFi";
      leafBody = "";
      screenDirty = true;
    } else if (childId == LEAF_DISPLAY_INFO) {
      pushNav();
      currentScreen = SCREEN_LEAF;
      leafTitle = "Display";
      leafBody = "";
      screenDirty = true;
    } else if (childId == LEAF_ABOUT) {
      pushNav();
      currentScreen = SCREEN_LEAF;
      leafTitle = "About";
      leafBody = "";
      screenDirty = true;
    } else if (childId == LEAF_FILES) {
      pushNav();
      currentScreen = SCREEN_FILES;
      fetchFileList();
      screenDirty = true;
    } else {
      openLeaf(menu.items[curIndex], "Not yet available on handheld.");
    }
  } else if (zone == "LEFT") {
    if (navDepth > 0) popNav();
    else goHome();  // LEFT from top-level menu → back to clock
  }
}

void handleFilesInput(String zone) {
  if (zone == "LEFT") { popNav(); return; }
  if (!fileListLoaded) {
    if (zone == "RIGHT" && fileListError.length() > 0) {
      fetchFileList();
      screenDirty = true;
    }
    return;
  }
  if (serverFileCount == 0) return;

  if (zone == "UP") {
    if (fileIndex > 0) {
      fileIndex--;
      if (fileIndex < fileScroll) fileScroll = fileIndex;
      screenDirty = true;
    }
  } else if (zone == "DOWN") {
    if (fileIndex < serverFileCount - 1) {
      fileIndex++;
      if (fileIndex >= fileScroll + VISIBLE_ITEMS) fileScroll = fileIndex - VISIBLE_ITEMS + 1;
      screenDirty = true;
    }
  } else if (zone == "SELECT" || zone == "RIGHT") {
    ServerFile& f = serverFiles[fileIndex];
    if (f.isImage) {
      pushNav();
      viewingFileName = f.name;
      currentScreen = SCREEN_IMAGE_VIEW;
      bool ok = downloadAndShowImage(f.name);
      if (!ok) {
        tft.fillScreen(COL_BG);
        tft.setTextColor(COL_ICON_BAD, COL_BG);
        tft.setTextSize(2);
        tft.setCursor(50, 100);
        tft.print("Load Failed");
        tft.setTextColor(COL_TEXT_DIM, COL_BG);
        tft.setTextSize(1);
        tft.setCursor(60, 130);
        tft.print("Press LEFT to go back.");
      }
      screenDirty = false;
    } else {
      pushNav();
      currentScreen = SCREEN_FILE_INFO;
      viewingFileName = f.name;
      screenDirty = true;
    }
  }
}

void handleImageViewInput(String zone) {
  if (zone == "LEFT") { freeImageBuffer(); popNav(); }
}

void handleFileInfoInput(String zone) {
  if (zone == "LEFT") popNav();
}

void handleLeafInput(String zone) {
  if (viewingNoteDetail) {
    if (zone == "UP" && noteDetailScrollY > 0) {
      noteDetailScrollY = max(0, noteDetailScrollY - 30);
      screenDirty = true;
    } else if (zone == "DOWN" && noteDetailScrollY < noteDetailMaxScroll) {
      noteDetailScrollY = min(noteDetailMaxScroll, noteDetailScrollY + 30);
      screenDirty = true;
    } else if (zone == "LEFT") {
      viewingNoteDetail = false;
      popNav();
    }
    return;
  }
  if (zone == "LEFT") popNav();
}

void handleResponseInput(String zone) {
  if (zone == "UP" && responseScrollY > 0) {
    responseScrollY = max(0, responseScrollY - 30);
    screenDirty = true;
  } else if (zone == "DOWN" && responseScrollY < responseMaxScroll) {
    responseScrollY = min(responseMaxScroll, responseScrollY + 30);
    screenDirty = true;
  }
  // No LEFT/exit case — HOME button is the only way out, handled separately
}

// ===================================================
//  GRID INPUT HANDLER
// ===================================================

void handleGridInput(String zone) {
  if (zone == "LEFT") {
    if (gridIndex % GRID_COLS > 0) {
      gridIndex--;
      screenDirty = true;
    } else {
      goHome();  // LEFT from first column exits to home
    }
    return;
  }
  if (zone == "UP") {
    if (gridIndex >= GRID_COLS) {
      gridIndex -= GRID_COLS;
      screenDirty = true;
    }
  } else if (zone == "DOWN") {
    if (gridIndex + GRID_COLS < GRID_ITEMS) {
      gridIndex += GRID_COLS;
      screenDirty = true;
    }
  } else if (zone == "RIGHT") {
    if ((gridIndex % GRID_COLS) < GRID_COLS - 1 && gridIndex + 1 < GRID_ITEMS) {
      gridIndex++;
      screenDirty = true;
    }
  } else if (zone == "SELECT") {
    openGridItem(gridIndex);
  }
}

void openGridItem(int idx) {
  pushNav();
  switch (idx) {
    case 0: // Notes
      currentScreen = SCREEN_NOTES_LIST;
      fetchNotes();
      screenDirty = true;
      break;
    case 1: // Email
      currentScreen = SCREEN_EMAIL_LIST;
      fetchEmails();
      screenDirty = true;
      break;
    case 2: // Alarms
      currentScreen = SCREEN_ALARMS_LIST;
      fetchAlarms();
      screenDirty = true;
      break;
    case 3: // Tasks
      currentScreen = SCREEN_TASKS_LIST;
      fetchTasks();
      screenDirty = true;
      break;
    case 4: // Files
      currentScreen = SCREEN_FILES;
      fetchFileList();
      screenDirty = true;
      break;
    case 5: // Chat — start voice recording (same as BELLA from home)
      navDepth--;  // undo the pushNav since startRecording manages its own screen
      isNoteRecording = false;
      startRecording();
      break;
    case 6: // Settings
      curMenuId = MENU_SETTINGS;
      curIndex = 0;
      curScroll = 0;
      currentScreen = SCREEN_SUBMENU;
      screenDirty = true;
      break;
  }
}

// ===================================================
//  EMAIL INPUT HANDLER
// ===================================================

void handleEmailListInput(String zone) {
  if (zone == "UP" && emailIndex > 0) {
    emailIndex--;
    if (emailIndex < emailScroll) emailScroll = emailIndex;
    screenDirty = true;
  } else if (zone == "DOWN" && emailIndex < emailCount - 1) {
    emailIndex++;
    if (emailIndex >= emailScroll + VISIBLE_ITEMS) emailScroll = emailIndex - VISIBLE_ITEMS + 1;
    screenDirty = true;
  } else if (zone == "SELECT") {
    if (emailCount > 0) {
      pushNav();
      viewingEmailIdx = emailIndex;
      currentScreen = SCREEN_EMAIL_DETAIL;
      screenDirty = true;
    }
  }
}

void handleEmailDetailInput(String zone) {
  // HOME button handles exit — but LEFT also works
  if (zone == "LEFT") popNav();
}

// ===================================================
//  NOTES INPUT HANDLER
// ===================================================

void handleNotesListInput(String zone) {
  if (zone == "UP" && noteIndex > 0) {
    noteIndex--;
    if (noteIndex < noteScroll) noteScroll = noteIndex;
    screenDirty = true;
  } else if (zone == "DOWN" && noteIndex < noteCount - 1) {
    noteIndex++;
    if (noteIndex >= noteScroll + VISIBLE_ITEMS) noteScroll = noteIndex - VISIBLE_ITEMS + 1;
    screenDirty = true;
  } else if (zone == "SELECT") {
    // View the selected note body
    if (noteCount > 0) {
      pushNav();
      viewingNoteIdx = noteIndex;
      viewingNoteDetail = true;
      noteDetailScrollY = 0;
      leafTitle = notes[noteIndex].title;
      leafBody = notes[noteIndex].body;
      currentScreen = SCREEN_LEAF;
      screenDirty = true;
    }
  }
}

void handleNotesAccuracyInput(String zone) {
  if (zone == "UP" || zone == "DOWN") {
    noteAccuracy = (noteAccuracy == "basic") ? "extreme" : "basic";
    screenDirty = true;
  }
  // BELLA button starts recording — handled in handlePhysicalButtons
}

// ===================================================
//  ALARMS INPUT HANDLER
// ===================================================

void handleAlarmsListInput(String zone) {
  if (zone == "UP" && alarmIndex > 0) {
    alarmIndex--;
    if (alarmIndex < alarmScroll) alarmScroll = alarmIndex;
    screenDirty = true;
  } else if (zone == "DOWN" && alarmIndex < alarmCount - 1) {
    alarmIndex++;
    if (alarmIndex >= alarmScroll + VISIBLE_ITEMS) alarmScroll = alarmIndex - VISIBLE_ITEMS + 1;
    screenDirty = true;
  } else if (zone == "SELECT") {
    // Toggle alarm
    if (alarmCount > 0) {
      toggleAlarmOnServer(alarmIndex);
      screenDirty = true;
    }
  }
}

// ===================================================
//  TASKS INPUT HANDLER
// ===================================================

void handleTasksListInput(String zone) {
  if (zone == "UP" && taskIndex > 0) {
    taskIndex--;
    if (taskIndex < taskScroll) taskScroll = taskIndex;
    screenDirty = true;
  } else if (zone == "DOWN" && taskIndex < taskCount - 1) {
    taskIndex++;
    if (taskIndex >= taskScroll + VISIBLE_ITEMS) taskScroll = taskIndex - VISIBLE_ITEMS + 1;
    screenDirty = true;
  } else if (zone == "SELECT") {
    if (taskCount > 0) {
      completeTaskOnServer(taskIndex);
      screenDirty = true;
    }
  }
}
// ===================================================
//  BELLA VOICE FLOW
// ===================================================

void startRecording() {
  // If a note upload is currently in progress, starting a NEW note recording
  // aborts it — it stays queued and will retry later.
  if (isNoteRecording && uploadInProgress) {
    abortCurrentUpload();
  }

  bool ok;
  if (isNoteRecording) {
    ok = startNoteRecordingSD();
  } else {
    ok = allocateAudioBuffer();
  }

  if (!ok) {
    Serial.println("Recording: failed to start (buffer/SD issue)");
    isNoteRecording = false;
    return;
  }

  recordedSamples = 0;
  isRecording = true;
  recordStartTime = millis();
  currentAudioLevel = 0;
  micDebugPrinted = false;

  // Flush any stale I2S data
  uint8_t flush[1024];
  size_t flushed;
  for (int i = 0; i < 10; i++) {
    i2s_read(I2S_PORT, flush, sizeof(flush), &flushed, pdMS_TO_TICKS(5));
  }

  currentScreen = SCREEN_BELLA_RECORD;
  screenDirty = true;
  Serial.printf("Recording: STARTED (%s)\n", isNoteRecording ? "note/SD" : "voice-chat/RAM");
}

void stopAndSend() {
  isRecording = false;
  Serial.printf("Recording: STOPPED (%d samples, %.1f sec)\n",
    recordedSamples, recordedSamples / (float)SAMPLE_RATE);

  if (recordedSamples < SAMPLE_RATE / 4) {
    // Less than 0.25s — too short, ignore
    Serial.println("Recording: Too short, ignoring");
    if (isNoteRecording) {
      if (noteRecordFile) {
        noteRecordFile.close();
        SD.remove(noteRecordPath);
        noteRecordPath = "";
      }
    } else {
      freeAudioBuffer();
    }
    isNoteRecording = false;
    goHome();
    return;
  }

  if (isNoteRecording) {
    // Non-blocking path: finalize file, queue it, return to Notes list immediately
    finishNoteRecordingAndQueue();
    isNoteRecording = false;
    // Pop back to the Notes list (or Grid if nav stack is shallow)
    if (navDepth > 0) popNav(); else { currentScreen = SCREEN_NOTES_LIST; }
    fetchNotes();  // refresh — queued item will show as "Transcribing..."
    screenDirty = true;
    return;
  }

  // Voice-chat path — unchanged, still blocking since it's an interactive Q&A
  currentScreen = SCREEN_BELLA_PROCESS;
  screenDirty = true;
  drawBellaProcessScreen();

  bool ok = sendAudioToServer();
  freeAudioBuffer();

  if (ok) {
    responseScrollY = 0;
    responseMaxScroll = 0;
    currentScreen = SCREEN_BELLA_RESPONSE;
  } else {
    bellaTranscription = "";
    bellaResponse = "Could not reach the server. Check WiFi and try again.";
    responseScrollY = 0;
    responseMaxScroll = 0;
    currentScreen = SCREEN_BELLA_RESPONSE;
  }
  screenDirty = true;
}

// ===================================================
//  DISPLAY SLEEP / WAKE
// ===================================================

void displaySleep() {
  if (displayAsleep) return;
  tft.writecommand(0x28);  // ILI9341 DISPLAY OFF (blanks panel)
  displayAsleep = true;
  Serial.println("Display: sleeping (HOME held 5s)");
}

void displayWake() {
  if (!displayAsleep) return;
  tft.writecommand(0x29);  // ILI9341 DISPLAY ON
  displayAsleep = false;
  screenDirty = true;
  Serial.println("Display: woke up");
}

// ===================================================
//  PHYSICAL BUTTONS
// ===================================================

bool homeWakeSwallow = false;

void handlePhysicalButtons() {
  bool homeState = digitalRead(BTN_HOME);
  bool bellaState = digitalRead(BTN_BELLA);

  // HOME pressed down (edge)
  if (lastHomeState == HIGH && homeState == LOW) {
    homePressStartTime = millis();
    homeLongPressFired = false;
    if (displayAsleep) {
      displayWake();
      homeWakeSwallow = true;
    } else {
      homeWakeSwallow = false;
    }
  }

  // HOME held down — check for long press (only while awake)
  if (homeState == LOW && !displayAsleep && !homeLongPressFired) {
    if (millis() - homePressStartTime >= HOME_LONGPRESS_MS) {
      displaySleep();
      homeLongPressFired = true;
    }
  }

  // HOME released (edge)
  if (lastHomeState == LOW && homeState == HIGH) {
    if (millis() - lastBtnTime > BTN_DEBOUNCE) {
      lastBtnTime = millis();
      if (homeWakeSwallow) {
        Serial.println("Button: HOME woke display (swallowed)");
      } else if (homeLongPressFired) {
        Serial.println("Button: HOME long-press release (already slept)");
      } else {
        goHome();
        Serial.println("Button: HOME pressed");
      }
    }
    homeWakeSwallow = false;
    homeLongPressFired = false;
  }

  // BELLA button
  if (lastBellaState == HIGH && bellaState == LOW) {
    if (displayAsleep) {
      // First press just wakes the display, doesn't start recording
      displayWake();
      lastBtnTime = millis();
      Serial.println("Button: BELLA woke display (swallowed)");
    } else if (millis() - lastBtnTime > BTN_DEBOUNCE) {
      lastBtnTime = millis();

      if (currentScreen == SCREEN_BELLA_RECORD && isRecording) {
        // Currently recording → stop and send
        Serial.println("Button: BELLA pressed (stop recording)");
        stopAndSend();
      } else if (currentScreen == SCREEN_BELLA_PROCESS) {
        // Processing — ignore button press
      } else if (currentScreen == SCREEN_CLOCK) {
        // Voice chat recording from home screen
        Serial.println("Button: BELLA pressed (voice chat)");
        isNoteRecording = false;
        startRecording();
      } else if (currentScreen == SCREEN_BELLA_RESPONSE) {
        // New voice chat recording from response screen
        Serial.println("Button: BELLA pressed (new voice chat)");
        isNoteRecording = false;
        startRecording();
      } else if (currentScreen == SCREEN_GRID) {
        // Select grid item
        Serial.printf("Button: BELLA pressed (grid select %d)\n", gridIndex);
        openGridItem(gridIndex);
      } else if (currentScreen == SCREEN_EMAIL_LIST) {
        // Open email detail
        if (emailCount > 0) {
          pushNav();
          viewingEmailIdx = emailIndex;
          currentScreen = SCREEN_EMAIL_DETAIL;
          screenDirty = true;
        }
      } else if (currentScreen == SCREEN_NOTES_LIST) {
        // Go to accuracy picker for new note recording
        pushNav();
        noteAccuracy = "basic";
        currentScreen = SCREEN_NOTES_ACCURACY;
        screenDirty = true;
      } else if (currentScreen == SCREEN_NOTES_ACCURACY) {
        // Start note recording with selected accuracy
        Serial.printf("Button: BELLA pressed (note recording, accuracy=%s)\n", noteAccuracy.c_str());
        isNoteRecording = true;
        startRecording();
      } else if (currentScreen == SCREEN_ALARMS_LIST) {
        // Toggle selected alarm
        if (alarmCount > 0) {
          toggleAlarmOnServer(alarmIndex);
          screenDirty = true;
        }
      } else if (currentScreen == SCREEN_TASKS_LIST) {
        // Mark selected task complete
        if (taskCount > 0) {
          completeTaskOnServer(taskIndex);
          screenDirty = true;
        }
      } else if (currentScreen == SCREEN_MENU || currentScreen == SCREEN_SUBMENU) {
        // Act as SELECT in settings menu
        handleMenuInput("SELECT");
      } else {
        // Default: ignore on other screens
        Serial.println("Button: BELLA pressed (no action on this screen)");
      }
    }
  }

  lastHomeState = homeState;
  lastBellaState = bellaState;
}

// ===================================================
//  SETUP
// ===================================================

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println("\n=== Bella v0.8.3 — ESP32-S3 ===\n");

  // Persistent session id for this boot, sent with every /live/talk_audio call
  uint64_t chipId = ESP.getEfuseMac();
  handheldSessionId = "handheld_" + String((uint32_t)(chipId & 0xFFFFFFFF), HEX) + "_" + String(millis());
  Serial.printf("Session: %s\n", handheldSessionId.c_str());

  pinMode(BTN_HOME, INPUT_PULLUP);
  pinMode(BTN_BELLA, INPUT_PULLUP);

  // Battery ADC setup
  analogReadResolution(12);
  analogSetPinAttenuation(BATTERY_ADC_PIN, ADC_11db);

  tft.init();
  tft.setRotation(1);

  TJpgDec.setSwapBytes(true);
  TJpgDec.setCallback(tjpg_tft_output);

  currentScreen = SCREEN_BOOT;
  screenDirty = true;
  bootStart = millis();

  initSD();
  initI2S();

  // Load cached state from SD (all fast, local, no network)
  loadWifiFromSD();
  loadNoteQueueFromSD();
  if (sdMounted && SD.exists("/bella/wallpaper.jpg")) {
    hasWallpaper = true;
    Serial.println("Wallpaper: found cached on SD (pre-boot check)");
  }

  // Take an initial battery reading before first draw
  batteryPercent = readBatteryPercent();
  lastBatteryRead = millis();

  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(100);

  // Heartbeat on Core 0
  xTaskCreatePinnedToCore(heartbeatTask, "heartbeat", 8192, NULL, 1, NULL, 0);
  Serial.println("Heartbeat task started on Core 0");

  // Note upload queue processor on Core 0
  xTaskCreatePinnedToCore(noteUploadTask, "noteUpload", 8192, NULL, 1, NULL, 0);
  Serial.println("Note upload task started on Core 0");
}

// ===================================================
//  MAIN LOOP
// ===================================================

void loop() {
  // Boot screen
  if (currentScreen == SCREEN_BOOT) {
    if (screenDirty) { drawBootScreen(); screenDirty = false; }
    if (millis() - bootStart >= BOOT_DURATION) {
      currentScreen = SCREEN_CLOCK;
      screenDirty = true;
      wifiScanAndConnect();
      if (wifiConnected) {
        screenDirty = true;
        if (!didPostConnectSyncThisBoot) {
          didPostConnectSyncThisBoot = true;
          syncWifiFromServer();
          checkAndDownloadWallpaper();
          screenDirty = true;
        }
      }
    }
    return;
  }

  // Background tasks
  wifiMaintain();
  ntpMaintain();
  clockMinuteCheck();
  batteryMaintain();

  if (screenDirtyFromHB) { screenDirtyFromHB = false; screenDirty = true; }

  // If recording, read I2S data continuously
  if (isRecording && currentScreen == SCREEN_BELLA_RECORD) {
    currentAudioLevel = readI2SChunk();

    // Auto-stop at max duration (1hr for notes, MAX_RECORD_SECONDS for voice chat)
    uint32_t maxSamples = isNoteRecording ? (SAMPLE_RATE * NOTE_MAX_RECORD_SECONDS) : audioBufferSize;
    if (recordedSamples >= maxSamples) {
      Serial.println("Recording: Max duration reached, auto-stopping");
      stopAndSend();
      return;
    }

    // Partial display update (every ~100ms to avoid flicker)
    static unsigned long lastRecordUpdate = 0;
    if (millis() - lastRecordUpdate > 100) {
      updateRecordingDisplay();
      lastRecordUpdate = millis();
    }
  }

  // Full screen redraws
  if (screenDirty) {
    switch (currentScreen) {
      case SCREEN_CLOCK:
        drawClockScreen();
        break;
      case SCREEN_GRID:
        drawGridScreen();
        break;
      case SCREEN_MENU:
      case SCREEN_SUBMENU:
        drawMenuScreen();
        break;
      case SCREEN_LEAF:
        if (viewingNoteDetail) drawNoteDetailScreen();
        else if (leafTitle == "Device Info") drawDeviceInfo();
        else if (leafTitle == "WiFi") drawWifiInfo();
        else if (leafTitle == "Display") drawDisplayInfo();
        else if (leafTitle == "About") drawAboutScreen();
        else drawLeafScreen();
        break;
      case SCREEN_FILES:
        drawFilesScreen();
        break;
      case SCREEN_IMAGE_VIEW:
        break;  // already rendered by downloadAndShowImage
      case SCREEN_FILE_INFO:
        drawFileInfoScreen();
        break;
      case SCREEN_EMAIL_LIST:
        drawEmailListScreen();
        break;
      case SCREEN_EMAIL_DETAIL:
        drawEmailDetailScreen();
        break;
      case SCREEN_NOTES_LIST:
        drawNotesListScreen();
        break;
      case SCREEN_NOTES_ACCURACY:
        drawNotesAccuracyScreen();
        break;
      case SCREEN_ALARMS_LIST:
        drawAlarmsListScreen();
        break;
      case SCREEN_TASKS_LIST:
        drawTasksListScreen();
        break;
      case SCREEN_BELLA_RECORD:
        drawBellaRecordScreen();
        break;
      case SCREEN_BELLA_PROCESS:
        drawBellaProcessScreen();
        break;
      case SCREEN_BELLA_RESPONSE:
        drawBellaResponseScreen();
        break;
      default:
        break;
    }
    screenDirty = false;
  }

  // Physical buttons (always active)
  handlePhysicalButtons();

  // Touch input (disabled during recording and processing)
  if (currentScreen != SCREEN_BELLA_RECORD &&
      currentScreen != SCREEN_BELLA_PROCESS) {
    if (millis() - lastTouchTime > TOUCH_DEBOUNCE) {
      int z = readZ();
      if (z > 30) {
        int x = readX();
        int y = readY();
        String zone = getZone(x, y);

        switch (currentScreen) {
          case SCREEN_CLOCK:        handleClockInput(zone);       break;
          case SCREEN_GRID:         handleGridInput(zone);        break;
          case SCREEN_MENU:
          case SCREEN_SUBMENU:      handleMenuInput(zone);        break;
          case SCREEN_LEAF:         handleLeafInput(zone);        break;
          case SCREEN_FILES:        handleFilesInput(zone);       break;
          case SCREEN_IMAGE_VIEW:   handleImageViewInput(zone);   break;
          case SCREEN_FILE_INFO:    handleFileInfoInput(zone);    break;
          case SCREEN_EMAIL_LIST:   handleEmailListInput(zone);   break;
          case SCREEN_EMAIL_DETAIL: handleEmailDetailInput(zone); break;
          case SCREEN_NOTES_LIST:   handleNotesListInput(zone);   break;
          case SCREEN_NOTES_ACCURACY: handleNotesAccuracyInput(zone); break;
          case SCREEN_ALARMS_LIST:  handleAlarmsListInput(zone);  break;
          case SCREEN_TASKS_LIST:   handleTasksListInput(zone);   break;
          case SCREEN_BELLA_RESPONSE: handleResponseInput(zone);  break;
          default: break;
        }

        lastTouchTime = millis();
        Serial.printf("Touch: z=%d x=%d y=%d zone=%s\n", z, x, y, zone.c_str());
      }
    }
  }
}
