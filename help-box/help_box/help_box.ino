// Help Box companion: buttons, lights and sound for a Meshtastic radio.
#include <EEPROM.h>
#include "protocol.h"

// ---------------- Config ----------------
#define SOUND_NONE 0
#define SOUND_PIEZO 1 // active piezo on BUZZER_PIN
#define SOUND_MIDI 2  // MIDI OUT on D1; takes over Serial, so no debug log

#define SOUND_MODE SOUND_MIDI
#define MIDI_CHANNEL 1     // 1..16
#define BUZZER_PIN -1      // -1 = none; HIGH = sound
#define BTN_OK_PIN 2
#define BTN_HELP_PIN 3
#define BTN_HURT_PIN 4
#define LED_GREEN_PIN 6
#define LED_RED_PIN 7
#define LED_ACTIVE_LOW true
#define LINK_RX_PIN 11     // from T3 IO4
#define LINK_TX_PIN 12     // to T3 IO34 through a divider
#define LINK_BAUD 9600
#define LINK_OVER_USB 0    // 1 = link on USB serial, for the laptop simulator
#define PIXEL_PIN 5
#define PIXEL_COUNT 0      // NeoPixels on the strip; 0 = none
#define PIXEL_MAX_BRIGHTNESS 40
#define POWER_SENSE_PIN -1 // -1 = none; LOW = on battery
#define GATEWAY_NAME ""    // "" = accept any sender

const uint32_t DEBOUNCE_MS = 25;
const uint32_t HOLD_MS = 1000;
const uint32_t LINE_QUIET_MS = 300;
const uint32_t ACK_SHOW_MS = 10000;
const uint32_t ROLL_CALL_SOUND_MS = 30000;
const uint8_t LINE_MAX_LEN = 63;

#if SOUND_MODE == SOUND_MIDI && LINK_OVER_USB
#error "SOUND_MIDI and LINK_OVER_USB both need Serial; pick one"
#endif
#define DEBUG_LOG (SOUND_MODE != SOUND_MIDI)

#if PIXEL_COUNT > 0
#include <Adafruit_NeoPixel.h>
Adafruit_NeoPixel strip(PIXEL_COUNT, PIXEL_PIN, NEO_GRB + NEO_KHZ800);
#endif

#if LINK_OVER_USB
#define LinkPort Serial
#elif defined(ARDUINO_ARCH_AVR)
#include <SoftwareSerial.h>
SoftwareSerial LinkPort(LINK_RX_PIN, LINK_TX_PIN);
#elif defined(ARDUINO_ARCH_RP2040)
#define LinkPort Serial1
#else
#error "No link port for this board"
#endif

// ---------------- Types and state ----------------
enum Phase : uint8_t { PHASE_IDLE, PHASE_PENDING, PHASE_FAILED };
enum Ask : uint8_t { ASK_NONE, ASK_REAL, ASK_DRILL };
enum Due : uint8_t { DUE_NOTHING, DUE_SEND, DUE_GIVE_UP };

// Highest priority first.
enum View : uint8_t {
  VIEW_HOLD,
  VIEW_FAILED,
  VIEW_SENDING,
  VIEW_ACKED,
  VIEW_ASKING,
  VIEW_DRILL,
  VIEW_STILL_LOOKING,
  VIEW_COMING,
  VIEW_LOW_BATTERY,
  VIEW_IDLE
};

struct Box {
  Phase phase;
  PressCode code; // kept after failure so a late ACK still matches
  uint8_t n;
  uint8_t step;    // sends in the current schedule; 0 = send as soon as allowed
  uint8_t txCount; // sends of this n
  uint32_t sentMs;
  bool answersRollCall;
  bool acked;
  uint32_t ackedMs;
  Ask ask;
  char rcId[ID_MAX_LEN + 1];
  bool coming;
  bool stillLooking;
};

struct Button {
  uint8_t pin;
  PressCode code;
  bool raw;
  bool down;
  uint32_t changedMs;
};

struct Note {
  uint8_t note; // MIDI note number; 0 = rest
  uint8_t velocity;
  uint16_t onMs;
  uint16_t offMs;
};

struct Player {
  const Note *next;
  Note current;
  uint8_t stepsLeft;
  bool sounding;
  uint32_t changedMs;
};

const Note SOUND_BOOT[] PROGMEM = {{60, 90, 200, 0}};
const Note SOUND_ROLL_CALL[] PROGMEM = {{76, 100, 250, 50}, {72, 100, 400, 0}};
const Note SOUND_DRILL[] PROGMEM = {{72, 40, 120, 0}};
const Note SOUND_ACK[] PROGMEM = {{84, 100, 80, 0}};
const Note SOUND_FAILED[] PROGMEM = {{69, 110, 200, 200}, {69, 110, 200, 200}, {69, 110, 200, 0}};
#define PLAY(pattern) play(pattern, sizeof(pattern) / sizeof(pattern[0]))

Box box;
Player player;
Button buttons[] = {
    {BTN_OK_PIN, PRESS_OK, false, false, 0},
    {BTN_HELP_PIN, PRESS_HELP, false, false, 0},
    {BTN_HURT_PIN, PRESS_HURT, false, false, 0},
};
const uint8_t BUTTON_COUNT = sizeof(buttons) / sizeof(buttons[0]);
int8_t heldButton = -1;
bool holdFired = false;
uint32_t holdStartMs = 0;

char line[LINE_MAX_LEN + 1];
uint8_t lineLen = 0;
bool lineTooLong = false;
uint32_t lastRxMs = 0;
uint32_t lastTxMs = 0;
bool everSent = false;

View view = VIEW_IDLE;
uint32_t viewSinceMs = 0;
bool rollCallSoundDue = false;
uint32_t rollCallSoundMs = 0;

// ---------------- Log ----------------
void logLine(const __FlashStringHelper *what, const char *detail = "") {
#if DEBUG_LOG
#if LINK_OVER_USB
  Serial.print(F("# ")); // lets the simulator tell logs from messages
#endif
  Serial.print(what);
  Serial.println(detail);
#else
  (void)what;
  (void)detail;
#endif
}

// ---------------- Protocol ----------------
void codeText(PressCode code, char *out) {
  switch (code) {
    case PRESS_OK: strcpy_P(out, PSTR(MSG_OK)); break;
    case PRESS_HELP: strcpy_P(out, PSTR(MSG_HELP)); break;
    case PRESS_HURT: strcpy_P(out, PSTR(MSG_HURT)); break;
    case PRESS_BOOT: strcpy_P(out, PSTR(MSG_BOOT)); break;
    default: out[0] = '\0'; break;
  }
}

bool isWord(const char *token, PGM_P word) { return strcasecmp_P(token, word) == 0; }

PressCode parseCode(const char *token) {
  if (isWord(token, PSTR(MSG_OK))) return PRESS_OK;
  if (isWord(token, PSTR(MSG_HELP))) return PRESS_HELP;
  if (isWord(token, PSTR(MSG_HURT))) return PRESS_HURT;
  if (isWord(token, PSTR(MSG_BOOT))) return PRESS_BOOT;
  return PRESS_NONE;
}

bool parseNumber(const char *token, uint8_t &out) {
  size_t len = strlen(token);
  if (len < 1 || len > 2) return false;
  for (size_t i = 0; i < len; i++) {
    if (!isDigit(token[i])) return false;
  }
  out = atoi(token);
  return true;
}

bool copyId(const char *token, char *out) {
  size_t len = strlen(token);
  if (len > ID_MAX_LEN) return false;
  for (size_t i = 0; i < len; i++) {
    if (!isAlphaNumeric(token[i])) return false;
  }
  strcpy(out, token);
  return true;
}

// Parses message text (sender removed), splitting it in place. Extra words make it chat.
GwMessage parseMessage(char *text) {
  GwMessage msg = {GW_UNKNOWN, PRESS_NONE, 0, ""};
  char *word[4];
  uint8_t count = 0;
  char *rest = NULL;
  for (char *t = strtok_r(text, " ", &rest); t && count < 4; t = strtok_r(NULL, " ", &rest)) {
    word[count++] = t;
  }

  if (count == 1) {
    if (isWord(word[0], PSTR(MSG_COMING))) msg.type = GW_COMING;
    else if (isWord(word[0], PSTR(MSG_DONE))) msg.type = GW_DONE;
  } else if (count == 2) {
    if (isWord(word[0], PSTR(MSG_STILL)) && isWord(word[1], PSTR(MSG_LOOKING))) {
      msg.type = GW_STILL_LOOKING;
    } else if (!isWord(word[1], PSTR(MSG_END)) && copyId(word[1], msg.id)) {
      if (isWord(word[0], PSTR(MSG_RC))) msg.type = GW_ROLL_CALL;
      else if (isWord(word[0], PSTR(MSG_RC_DRILL))) msg.type = GW_DRILL;
    }
  } else if (count == 3) {
    if (isWord(word[0], PSTR(MSG_ACK))) {
      msg.code = parseCode(word[1]);
      if (msg.code != PRESS_NONE && parseNumber(word[2], msg.n)) msg.type = GW_ACK;
    } else if (isWord(word[0], PSTR(MSG_RC)) && isWord(word[1], PSTR(MSG_END)) &&
               copyId(word[2], msg.id)) {
      msg.type = GW_ROLL_CALL_END;
    }
  }
  return msg;
}

// Returns the text of a "ShortName: text" line from an accepted sender, else NULL.
char *messageText(char *received) {
  char *sep = strstr(received, ": ");
  if (!sep) return NULL;
  *sep = '\0';
  while (*received == ' ') received++;
  if (GATEWAY_NAME[0] != '\0' && strcasecmp(received, GATEWAY_NAME) != 0) return NULL;
  return sep + 2;
}

// ---------------- Press counter ----------------
uint8_t nextPressNumber() {
  uint8_t last = EEPROM.read(0);
  uint8_t n = (last < PRESS_COUNTER_MOD) ? (last + 1) % PRESS_COUNTER_MOD : 0;
#if defined(ARDUINO_ARCH_RP2040)
  EEPROM.write(0, n);
  EEPROM.commit();
#else
  EEPROM.update(0, n);
#endif
  return n;
}

// ---------------- State machine ----------------
Due resendDue(uint8_t step, uint32_t sinceSendMs) {
  if (step == 0) return DUE_SEND;
  if (sinceSendMs < RESEND_DELAYS_MS[step - 1]) return DUE_NOTHING;
  return step < MAX_SENDS ? DUE_SEND : DUE_GIVE_UP;
}

void press(PressCode code) {
  if (box.phase == PHASE_PENDING && box.code == code) {
    box.step = 0;
  } else {
    box.phase = PHASE_PENDING;
    box.code = code;
    box.n = nextPressNumber();
    box.step = 0;
    box.txCount = 0;
    box.answersRollCall = false;
  }
  if (code != PRESS_BOOT && box.ask != ASK_NONE) box.answersRollCall = true;
  box.acked = false;
  char name[6];
  codeText(code, name);
  logLine(F("press "), name);
}

void clearFailure() {
  if (box.phase == PHASE_FAILED) box.phase = PHASE_IDLE;
}

void onAck(const GwMessage &msg) {
  if (box.phase == PHASE_IDLE || msg.code != box.code || msg.n != box.n) {
    logLine(F("ignored: ack mismatch"));
    return;
  }
  box.phase = PHASE_IDLE;
  box.acked = true;
  box.ackedMs = millis();
  if (box.answersRollCall) box.ask = ASK_NONE;
  PLAY(SOUND_ACK);
  logLine(F("act acked"));
}

// A repeat of an answered roll-call means the gateway missed the answer, so ask again.
void onRollCall(Ask ask, const char *id) {
  bool sameId = strcasecmp(box.rcId, id) == 0;
  bool repeat = sameId && box.ask == ask;
  if (!sameId) box.answersRollCall = false;
  strcpy(box.rcId, id);
  box.ask = ask;
  if (!repeat && ask == ASK_REAL) rollCallSoundDue = true;
  if (!repeat && ask == ASK_DRILL) PLAY(SOUND_DRILL);
  logLine(ask == ASK_DRILL ? F("act drill ") : F("act asking "), id);
}

void applyMessage(const GwMessage &msg) {
  switch (msg.type) {
    case GW_ACK:
      onAck(msg);
      break;
    case GW_ROLL_CALL:
      onRollCall(ASK_REAL, msg.id);
      break;
    case GW_DRILL:
      onRollCall(ASK_DRILL, msg.id);
      break;
    case GW_ROLL_CALL_END:
      if (box.rcId[0] != '\0' && strcasecmp(box.rcId, msg.id) != 0) {
        logLine(F("ignored: other id"));
        break;
      }
      box.ask = ASK_NONE;
      box.rcId[0] = '\0';
      box.answersRollCall = false;
      logLine(F("act asking-end"));
      break;
    case GW_COMING:
      box.coming = true;
      box.stillLooking = false;
      clearFailure();
      logLine(F("act help-coming"));
      break;
    case GW_STILL_LOOKING:
      box.stillLooking = true;
      clearFailure();
      logLine(F("act still-looking"));
      break;
    case GW_DONE:
      box.coming = false;
      box.stillLooking = false;
      logLine(F("act cleared"));
      break;
    default:
      logLine(F("ignored: unknown"));
      break;
  }
}

View pickView(const Box &b, bool holding, bool lowBattery) {
  if (holding) return VIEW_HOLD;
  if (b.phase == PHASE_FAILED) return VIEW_FAILED;
  if (b.phase == PHASE_PENDING) return VIEW_SENDING;
  if (b.acked) return VIEW_ACKED;
  if (b.ask == ASK_REAL) return VIEW_ASKING;
  if (b.ask == ASK_DRILL) return VIEW_DRILL;
  if (b.stillLooking) return VIEW_STILL_LOOKING;
  if (b.coming) return VIEW_COMING;
  if (lowBattery) return VIEW_LOW_BATTERY;
  return VIEW_IDLE;
}

// ---------------- Input ----------------
bool debounce(Button &b) {
  bool reading = digitalRead(b.pin) == LOW;
  uint32_t now = millis();
  if (reading != b.raw) {
    b.raw = reading;
    b.changedMs = now;
  }
  if (b.raw == b.down || now - b.changedMs < DEBOUNCE_MS) return false;
  b.down = b.raw;
  return true;
}

// Only a fresh press can take over, so a button must be released before it fires again.
void readButtons() {
  for (uint8_t i = 0; i < BUTTON_COUNT; i++) {
    if (debounce(buttons[i]) && buttons[i].down && heldButton < 0) {
      heldButton = i;
      holdFired = false;
      holdStartMs = millis();
    }
  }
  if (heldButton < 0) return;
  const Button &b = buttons[heldButton];
  if (!b.down) {
    if (!holdFired) logLine(F("hold cancelled"));
    heldButton = -1;
  } else if (!holdFired && (b.code == PRESS_OK || millis() - holdStartMs >= HOLD_MS)) {
    holdFired = true;
    press(b.code);
  }
}

bool isHolding() {
  return heldButton >= 0 && !holdFired && buttons[heldButton].code != PRESS_OK;
}

// 0..255 of the way to firing.
uint8_t holdProgress() {
  if (!isHolding()) return 0;
  uint32_t held = millis() - holdStartMs;
  return held >= HOLD_MS ? 255 : held * 255 / HOLD_MS;
}

bool isLowBattery() {
  return POWER_SENSE_PIN >= 0 && digitalRead(POWER_SENSE_PIN) == LOW;
}

// ---------------- Link ----------------
void handleLine() {
  line[lineLen] = '\0';
  lineLen = 0;
  if (lineTooLong) {
    lineTooLong = false;
    logLine(F("ignored: long line"));
    return;
  }
  logLine(F("rx "), line);
  char *text = messageText(line);
  if (!text) {
    logLine(F("ignored: sender"));
    return;
  }
  applyMessage(parseMessage(text));
}

void readLink() {
  while (LinkPort.available()) {
    char c = LinkPort.read();
    lastRxMs = millis();
    if (c == '\n' || c == '\r') {
      if (lineLen > 0) handleLine();
    } else if ((uint8_t)c >= 0x20 && c != 0x7F) { // UTF-8 bytes in names pass too
      if (lineLen < LINE_MAX_LEN) line[lineLen++] = c;
      else lineTooLong = true;
    }
  }
  if (lineLen > 0 && millis() - lastRxMs >= LINE_QUIET_MS) handleLine();
}

// SoftwareSerial TX blocks interrupts, so sending while a byte arrives corrupts it.
bool lineQuiet() {
  if (LinkPort.available()) return false;
  uint32_t now = millis();
  return now - lastRxMs >= LINE_QUIET_MS && now - lastTxMs >= LINE_QUIET_MS;
}

void sendPress() {
  char name[6];
  codeText(box.code, name);
  char out[10];
  snprintf_P(out, sizeof(out), PSTR("%s %u"), name, box.n);
  LinkPort.print(out);
#if LINK_OVER_USB
  LinkPort.write('\n');
#endif
  lastTxMs = millis();
  everSent = true;
  box.sentMs = lastTxMs;
  box.step++;
  char detail[20];
  snprintf_P(detail, sizeof(detail), PSTR("%s resend %u"), out, box.txCount++);
  logLine(F("tx "), detail);
}

void serviceState() {
  if (box.acked && millis() - box.ackedMs >= ACK_SHOW_MS) box.acked = false;
  if (box.phase != PHASE_PENDING) return;
  Due due = resendDue(box.step, millis() - box.sentMs);
  if (due == DUE_GIVE_UP) {
    box.phase = PHASE_FAILED;
    PLAY(SOUND_FAILED);
    logLine(F("no ack, giving up"));
  } else if (due == DUE_SEND && lineQuiet() &&
             (!everSent || millis() - lastTxMs >= MIN_SEND_GAP_MS)) {
    sendPress();
  }
}

// ---------------- Display ----------------
bool blinkOn(uint32_t t, uint16_t period, uint16_t onMs) { return t % period < onMs; }

bool doubleBlink(uint32_t t) {
  uint16_t p = t % 2000;
  return p < 100 || (p >= 200 && p < 300);
}

// Triangle wave from 0 up to peak and back.
uint8_t breathe(uint32_t t, uint16_t period, uint8_t peak) {
  uint16_t half = period / 2;
  uint16_t p = t % period;
  if (p > half) p = period - p;
  return (uint32_t)p * peak / half;
}

void writeLeds(uint8_t green, bool red) {
  analogWrite(LED_GREEN_PIN, LED_ACTIVE_LOW ? 255 - green : green);
  digitalWrite(LED_RED_PIN, red != LED_ACTIVE_LOW ? HIGH : LOW);
}

// Toggles faster as the hold fills.
bool holdBlink() {
  static bool lit = false;
  static uint32_t toggledMs = 0;
  uint32_t now = millis();
  if (now - viewSinceMs < 20) {
    lit = true;
    toggledMs = now;
  } else if (now - toggledMs >= 200U - holdProgress() * 160UL / 255) {
    lit = !lit;
    toggledMs = now;
  }
  return lit;
}

void showLeds(View v, uint32_t t) {
  uint8_t green = 0;
  bool red = false;
  switch (v) {
    case VIEW_HOLD: red = holdBlink(); break;
    case VIEW_FAILED: red = blinkOn(t, 250, 125); break;
    case VIEW_SENDING: green = blinkOn(t, 250, 125) ? 255 : 0; break;
    case VIEW_ACKED: green = 255; break;
    case VIEW_ASKING:
      green = blinkOn(t, 1000, 500) ? 255 : 0;
      red = !green;
      break;
    case VIEW_DRILL:
      red = doubleBlink(t);
      green = red ? 255 : 0;
      break;
    case VIEW_STILL_LOOKING:
      red = blinkOn(t, 2000, 1000);
      green = red ? 255 : 0;
      break;
    case VIEW_COMING: green = blinkOn(t, 2000, 1000) ? 255 : 0; break;
    case VIEW_LOW_BATTERY: red = blinkOn(t, 2300, 300); break;
    case VIEW_IDLE: green = breathe(t, 4000, 30); break;
  }
  writeLeds(green, red);
}

#if PIXEL_COUNT > 0
uint32_t pixelColor(View v, uint32_t t, uint16_t i) {
  switch (v) {
    case VIEW_HOLD: {
      uint16_t filled = ((uint32_t)holdProgress() * PIXEL_COUNT + 254) / 255;
      if (i >= filled) return 0;
      return buttons[heldButton].code == PRESS_HELP ? strip.Color(255, 180, 0)
                                                    : strip.Color(255, 0, 0);
    }
    case VIEW_FAILED: return blinkOn(t, 500, 250) ? strip.Color(255, 0, 0) : 0;
    case VIEW_SENDING: {
      uint16_t head = (t / 80) % PIXEL_COUNT;
      uint16_t behind = (head + PIXEL_COUNT - i) % PIXEL_COUNT;
      return behind < 3 ? strip.Color(255, 110, 0) : 0;
    }
    case VIEW_ACKED: return strip.Color(0, 255, 0);
    case VIEW_ASKING: return blinkOn(t, 1000, 500) ? strip.Color(0, 0, 255) : 0;
    case VIEW_DRILL: return doubleBlink(t) ? strip.Color(0, 0, 255) : 0;
    case VIEW_STILL_LOOKING: {
      uint8_t level = breathe(t, 2000, 255);
      return strip.Color(level, level * 110UL / 255, 0);
    }
    case VIEW_COMING: {
      uint8_t level = breathe(t, 2000, 255);
      return strip.Color(level, level, level);
    }
    case VIEW_LOW_BATTERY: return blinkOn(t, 2000, 1000) ? strip.Color(255, 60, 0) : 0;
    default: {
      uint8_t level = breathe(t, 4000, 80);
      return strip.Color(level, level, level);
    }
  }
}

// A hash of the frame costs less RAM than a second copy of a long strip.
uint32_t frameHash() {
  const uint8_t *bytes = strip.getPixels();
  uint32_t hash = 2166136261UL;
  for (uint16_t i = 0; i < PIXEL_COUNT * 3; i++) hash = (hash ^ bytes[i]) * 16777619UL;
  return hash;
}

// show() blocks interrupts, so call it rarely and never while bytes are arriving.
void updatePixels(View v, uint32_t t) {
  static uint32_t shownHash = 0;
  static uint32_t frameMs = 0;
  uint32_t now = millis();
  if (now - frameMs < 33) return;
#if defined(ARDUINO_ARCH_AVR)
  if (LinkPort.available() || now - lastRxMs < 20) return;
#endif
  frameMs = now;
  for (uint16_t i = 0; i < PIXEL_COUNT; i++) strip.setPixelColor(i, pixelColor(v, t, i));
  uint32_t hash = frameHash();
  if (hash == shownHash) return;
  shownHash = hash;
  strip.show();
}
#endif

#if DEBUG_LOG
void logView(View v) {
  static const char names[][14] PROGMEM = {
      "hold",  "failed",        "sending",     "acked",   "asking",
      "drill", "still-looking", "help-coming", "low-batt", "idle"};
  char name[14];
  strcpy_P(name, names[v]);
  logLine(F("state "), name);
}
#endif

void updateDisplay() {
  View next = pickView(box, isHolding(), isLowBattery());
  if (next != view) {
    view = next;
    viewSinceMs = millis();
#if DEBUG_LOG
    logView(view);
#endif
  }
  uint32_t t = millis() - viewSinceMs;
  showLeds(view, t);
#if PIXEL_COUNT > 0
  updatePixels(view, t);
#endif
}

// ---------------- Sound ----------------
void sendMidi(uint8_t status, uint8_t data1, uint8_t data2) {
#if SOUND_MODE == SOUND_MIDI
  Serial.write(status | (MIDI_CHANNEL - 1));
  Serial.write(data1);
  Serial.write(data2);
#else
  (void)status;
  (void)data1;
  (void)data2;
#endif
}

void noteOn(uint8_t note, uint8_t velocity) {
  if (note == 0) return;
  if (SOUND_MODE == SOUND_PIEZO && BUZZER_PIN >= 0) digitalWrite(BUZZER_PIN, HIGH);
  sendMidi(0x90, note, velocity);
}

void noteOff(uint8_t note) {
  if (note == 0) return;
  if (SOUND_MODE == SOUND_PIEZO && BUZZER_PIN >= 0) digitalWrite(BUZZER_PIN, LOW);
  sendMidi(0x80, note, 0);
}

void startStep() {
  memcpy_P(&player.current, player.next++, sizeof(Note));
  noteOn(player.current.note, player.current.velocity);
  player.sounding = true;
  player.changedMs = millis();
}

// Replaces whatever is playing, ending its note first so none hangs.
void play(const Note *pattern, uint8_t steps) {
  if (player.sounding) noteOff(player.current.note);
  player.next = pattern;
  player.stepsLeft = steps;
  startStep();
}

void servicePlayer() {
  if (player.stepsLeft == 0) return;
  uint32_t elapsed = millis() - player.changedMs;
  if (player.sounding) {
    if (elapsed < player.current.onMs) return;
    noteOff(player.current.note);
    player.sounding = false;
    player.changedMs = millis();
  } else if (elapsed >= player.current.offMs && --player.stepsLeft > 0) {
    startStep();
  }
}

void updateSound() {
  uint32_t now = millis();
  if (view == VIEW_ASKING &&
      (rollCallSoundDue || now - rollCallSoundMs >= ROLL_CALL_SOUND_MS)) {
    rollCallSoundDue = false;
    rollCallSoundMs = now;
    PLAY(SOUND_ROLL_CALL);
  }
  servicePlayer();
}

// ---------------- Setup and loop ----------------
// Blocking is fine here: nothing else is running yet.
void selfTest() {
  PLAY(SOUND_BOOT);
  for (uint8_t step = 0; step < 4; step++) {
    writeLeds(step < 2 ? 255 : 0, step >= 2);
#if PIXEL_COUNT > 0
    const uint32_t colors[] = {strip.Color(255, 0, 0), strip.Color(0, 255, 0),
                               strip.Color(0, 0, 255), strip.Color(255, 255, 255)};
    strip.fill(colors[step]);
    strip.show();
#endif
    uint32_t start = millis();
    while (millis() - start < 300) servicePlayer();
  }
  writeLeds(0, false);
}

void setup() {
  for (uint8_t i = 0; i < BUTTON_COUNT; i++) {
    pinMode(buttons[i].pin, INPUT_PULLUP);
  }
  pinMode(LED_GREEN_PIN, OUTPUT);
  pinMode(LED_RED_PIN, OUTPUT);
  writeLeds(0, false);
  if (SOUND_MODE == SOUND_PIEZO && BUZZER_PIN >= 0) pinMode(BUZZER_PIN, OUTPUT);
  if (POWER_SENSE_PIN >= 0) pinMode(POWER_SENSE_PIN, INPUT_PULLUP);
#if defined(ARDUINO_ARCH_RP2040)
  EEPROM.begin(256);
#endif

#if LINK_OVER_USB
  Serial.begin(LINK_BAUD);
#else
  Serial.begin(SOUND_MODE == SOUND_MIDI ? 31250 : 115200);
  LinkPort.begin(LINK_BAUD);
#endif
  sendMidi(0xB0, 123, 0); // All Notes Off, in case a reset left one hanging

#if PIXEL_COUNT > 0
  strip.begin();
  strip.setBrightness(PIXEL_MAX_BRIGHTNESS);
#endif
  selfTest();
  // A button already down at boot must be released before it counts.
  for (uint8_t i = 0; i < BUTTON_COUNT; i++) {
    buttons[i].raw = buttons[i].down = digitalRead(buttons[i].pin) == LOW;
  }
  press(PRESS_BOOT);
}

void loop() {
  readButtons();
  readLink();
  serviceState();
  updateDisplay();
  updateSound();
}
