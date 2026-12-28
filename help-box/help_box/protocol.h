// Message vocabulary and send timing shared with the gateway.
#pragma once
#include <Arduino.h>

// Box -> gateway: "<code> <n>"
#define MSG_OK "OK"
#define MSG_HELP "HELP"
#define MSG_HURT "HURT"
#define MSG_BOOT "BOOT"

// Gateway -> box, matched one word at a time
#define MSG_ACK "ACK"       // ACK <code> <n>
#define MSG_RC "RC"         // RC <id>
#define MSG_RC_DRILL "RCD"  // RCD <id>
#define MSG_END "END"       // RC END <id>
#define MSG_COMING "COMING"
#define MSG_STILL "STILL"   // STILL LOOKING
#define MSG_LOOKING "LOOKING"
#define MSG_DONE "DONE"

const uint8_t PRESS_COUNTER_MOD = 100;
const uint8_t ID_MAX_LEN = 8;

// Wait after each send of one press; the last entry is the wait before giving up.
const uint32_t RESEND_DELAYS_MS[] = {30000UL, 60000UL, 120000UL, 30000UL};
const uint8_t MAX_SENDS = sizeof(RESEND_DELAYS_MS) / sizeof(RESEND_DELAYS_MS[0]);
const uint32_t MIN_SEND_GAP_MS = 10000UL;

enum PressCode : uint8_t { PRESS_NONE, PRESS_OK, PRESS_HELP, PRESS_HURT, PRESS_BOOT };

enum MsgType : uint8_t {
  GW_UNKNOWN,
  GW_ACK,
  GW_ROLL_CALL,
  GW_DRILL,
  GW_ROLL_CALL_END,
  GW_COMING,
  GW_STILL_LOOKING,
  GW_DONE
};

struct GwMessage {
  MsgType type;
  PressCode code;          // ACK only
  uint8_t n;               // ACK only
  char id[ID_MAX_LEN + 1]; // roll-call messages only
};
