#include <stdint.h>

/* Verified stock + v2.3-final firmware addresses (Thumb bit 0 = 1 for functions) */
#define FW_GET_MS_ADDR          0x600d3619u
#define FW_LED_SET_SOLID_ADDR   0x600d8d5bu
#define V23_USB_SEND_INPUT_ADDR 0x60142281u
#define V23_BLE_SEND_INPUT_ADDR 0x601423b1u

#define LP5562_OBJ_ADDR         0x2000a7c4u
#define HAPTICS_MOTORS_ADDR     0x2001a430u
#define V4_STATE_ADDR           0x2002a9c0u
#define V4_MAGIC                0x56344d4fu /* "V4MO" */

typedef uint32_t (*fw_get_ms_fn)(void);
typedef uint32_t (*fw_led_set_solid_fn)(void *lp5562, uint32_t r, uint32_t a, uint32_t b, uint32_t w);
typedef uint32_t (*v23_usb_send_fn)(void *handle, uint32_t ep, const uint8_t *data, uint32_t len);
typedef uint32_t (*v23_ble_send_fn)(void *hid_srv, void *report_obj);

typedef const uint8_t *(*report_get_fn)(void *self, uint32_t *out_len);

typedef struct {
    const report_get_fn *vtable;
    const uint8_t *buf;
    uint32_t len;
} proxy_report_t;

/* 64-byte state block at 0x2002a9c0..0x2002a9ff (unused RAM above v2.3's 0x2002a840..0x2002a9bf) */
typedef struct {
    uint32_t magic;
    uint32_t last_input_ms;
    uint32_t connect_ms;
    uint32_t last_led_ms;
    uint32_t asst_down_ms;
    uint32_t feedback_until_ms;
    uint8_t  led_mode;         /* 0=Rumble+Trig, 1=RumbleOnly, 2=StealthOff, 3=ClassicWhite */
    uint8_t  led_initialized;
    uint8_t  last_r;
    uint8_t  last_a;
    uint8_t  last_w;
    uint8_t  env_r;
    uint8_t  env_a;
    uint8_t  asst_prev;
    uint8_t  asst_moved;
    uint8_t  pad[23];
} v4_state_t;

static inline uint32_t fw_get_ms(void) {
    return ((fw_get_ms_fn)FW_GET_MS_ADDR)();
}

static inline void fw_led_set_solid(uint8_t r, uint8_t a, uint8_t w) {
    ((fw_led_set_solid_fn)FW_LED_SET_SOLID_ADDR)((void *)LP5562_OBJ_ADDR, r, a, 0u, w);
}

static v4_state_t *get_state(uint32_t now) {
    v4_state_t *st = (v4_state_t *)V4_STATE_ADDR;
    if (st->magic != V4_MAGIC) {
        uint8_t *p = (uint8_t *)st;
        for (uint32_t i = 0; i < sizeof(v4_state_t); i++) {
            p[i] = 0u;
        }
        st->magic = V4_MAGIC;
        st->connect_ms = now;
        st->last_input_ms = now;
        st->last_r = 0xffu;
        st->last_a = 0xffu;
        st->last_w = 0xffu;
    }
    return st;
}

/*
 * Runs on every input report inside FreeRTOS input_task (safe for mutex-locked I2C):
 *  1) Assistant Hold = Sniper Mode (50% right-stick precision); Short Tap (<280ms) = Cycle LED mode
 *  2) Smooth 25Hz Rumble + Trigger Reactive LP5562 LED ring (reads live motors from 0x2001a430)
 */
static void v4_on_input_tick(uint8_t rep[10]) {
    uint32_t now = fw_get_ms();
    v4_state_t *st = get_state(now);

    /* Detect fresh connect / reconnect after >1.5s input gap so native connect fade can finish */
    if ((now - st->last_input_ms) > 1500u) {
        st->connect_ms = now;
        st->led_initialized = 0u;
        st->asst_prev = 0u;
        st->asst_moved = 0u;
    }
    st->last_input_ms = now;

    /* 1. Assistant button (rep[2] bit 1): Hold = Sniper Mode, Short Tap = Cycle LED Mode */
    uint8_t asst = (rep[2] & 0x02u) ? 1u : 0u;
    uint8_t force_led = 0u;

    if (asst && !st->asst_prev) {
        st->asst_down_ms = now;
        st->asst_moved = 0u;
    }

    if (asst) {
        int32_t dx = (int32_t)rep[6] - 128;
        int32_t dy = (int32_t)rep[7] - 128;
        if (dx < -28 || dx > 28 || dy < -28 || dy > 28) {
            st->asst_moved = 1u;
        }
        /* Halve right-stick sensitivity cleanly around center 128 */
        rep[6] = (uint8_t)(128 + (dx / 2));
        rep[7] = (uint8_t)(128 + (dy / 2));
    } else if (st->asst_prev) {
        uint32_t held_ms = now - st->asst_down_ms;
        if (held_ms < 280u && !st->asst_moved) {
            st->led_mode = (uint8_t)((st->led_mode + 1u) & 3u);
            st->feedback_until_ms = now + 260u;
            if (st->feedback_until_ms == 0u) {
                st->feedback_until_ms = 1u;
            }
            st->led_initialized = 0u;
            force_led = 1u;
        }
    }
    st->asst_prev = asst;

    /* 2. Rate-limited 25Hz (40ms) LP5562 LED update */
    if (!force_led && (now - st->last_led_ms) < 40u) {
        return;
    }
    st->last_led_ms = now;

    /* Live motor values written by 0x60058aa8 (covers BOTH BLE and USB rumble!) */
    const volatile uint16_t *live_motors = (const volatile uint16_t *)HAPTICS_MOTORS_ADDR;
    uint32_t m_left  = (uint32_t)(live_motors[0] >> 8);  /* 0..255 heavy motor */
    uint32_t m_right = (uint32_t)(live_motors[1] >> 8);  /* 0..255 crisp motor */

    /* Wait 700ms after connect before taking over idle LED (unless rumble or mode switch occurs) */
    if (!force_led && !st->led_initialized && m_left == 0u && m_right == 0u && (now - st->connect_ms) < 700u) {
        return;
    }

    /* Compute rumble target colors: heavy Left -> vivid Red, crisp Right -> bright Amber */
    uint32_t targ_r = m_left;
    uint32_t targ_a = m_right;
    if (m_left > 150u) {
        uint32_t boost_a = m_left >> 1;
        if (boost_a > targ_a) targ_a = boost_a;
    }
    if (m_right > 0u) {
        uint32_t bleed_r = m_right / 3u;
        if (bleed_r > targ_r) targ_r = bleed_r;
    }

    /* Instant attack, smooth exponential decay (~200ms tail) */
    if (targ_r >= st->env_r) {
        st->env_r = (uint8_t)targ_r;
    } else {
        uint32_t dec = ((uint32_t)st->env_r * 165u) >> 8;
        st->env_r = (dec < 6u) ? 0u : (uint8_t)dec;
    }
    if (targ_a >= st->env_a) {
        st->env_a = (uint8_t)targ_a;
    } else {
        uint32_t dec = ((uint32_t)st->env_a * 165u) >> 8;
        st->env_a = (dec < 6u) ? 0u : (uint8_t)dec;
    }

    uint8_t out_r = 0u, out_a = 0u, out_w = 0u;
    uint8_t sniper_vis = (asst && (now - st->asst_down_ms) >= 160u) ? 1u : 0u;

    /* In Mode 0 (Standard-Licht) on fresh boot/connect, leave Google's native white untouched until interacted with */
    if (st->led_mode == 0u && !st->led_initialized && !force_led && !sniper_vis && st->feedback_until_ms == 0u) {
        return;
    }

    /* Brief 260ms mode-switch visual confirmation */
    if (st->feedback_until_ms != 0u && (int32_t)(now - st->feedback_until_ms) < 0) {
        switch (st->led_mode) {
            case 0u: out_r = 0u;   out_a = 0u;   out_w = 255u; break; /* Standard White: Bright White */
            case 1u: out_r = 210u; out_a = 210u; out_w = 0u;   break; /* Rumble+Trigger: Red+Amber */
            case 2u: out_r = 220u; out_a = 0u;   out_w = 0u;   break; /* Rumble-Only: Pure Red */
            default: out_r = 0u;   out_a = 64u;  out_w = 0u;   break; /* Stealth Off: Brief dim Amber */
        }
    } else {
        st->feedback_until_ms = 0u;
        switch (st->led_mode) {
            case 0u:
                /* Mode 0 (Default on power-on): Standard Steady White */
                out_r = 0u;
                out_a = sniper_vis ? 80u : 0u;
                out_w = 255u;
                break;
            case 1u: {
                /* Mode 1: Rumble + Trigger Reactive with subtle warm-white idle */
                uint32_t trig = (rep[8] > rep[9]) ? rep[8] : rep[9];
                uint32_t trig_a = 0u;
                if (trig > 14u) {
                    trig_a = ((trig - 14u) * 190u) / 241u;
                }
                out_r = st->env_r;
                out_a = (st->env_a > trig_a) ? st->env_a : (uint8_t)trig_a;
                uint32_t act = (out_r > out_a) ? out_r : out_a;
                /* Dim idle white cleanly so Red/Orange stay rich and saturated */
                out_w = (act >= 96u) ? 0u : (uint8_t)((28u * (96u - act)) / 96u);
                if (sniper_vis) {
                    if (out_w < 120u) out_w = 120u;
                    if (out_a < 70u)  out_a = 70u;
                }
                break;
            }
            case 2u:
                /* Mode 2: Rumble-Only (Dark room: OFF when idle, flashes Red/Amber on rumble) */
                out_r = st->env_r;
                out_a = st->env_a;
                out_w = sniper_vis ? 48u : 0u;
                break;
            default:
                /* Mode 3: Stealth / Completely OFF */
                out_r = 0u;
                out_a = 0u;
                out_w = 0u;
                break;
        }
    }

    if (!st->led_initialized || out_r != st->last_r || out_a != st->last_a || out_w != st->last_w) {
        fw_led_set_solid(out_r, out_a, out_w);
        st->last_r = out_r;
        st->last_a = out_a;
        st->last_w = out_w;
        st->led_initialized = 1u;
    }
}

/* Stack proxy vtable callback for reusing v2.3-final's exact BLE Xbox report packer */
static const uint8_t *proxy_get_data(void *self, uint32_t *out_len) {
    proxy_report_t *p = (proxy_report_t *)self;
    *out_len = p->len;
    return p->buf;
}

static const report_get_fn proxy_vtable[1] = { proxy_get_data };

#define STOCK_BLE_SEND_INPUT_ADDR 0x60081551u

/* Hook replacing 0x601423b1 / 0x60081551 at 0x00c1d8 (BLE Input Report) */
uint32_t ble_send_input_v4(void *hid_srv, void *orig_report_obj) {
    if (!orig_report_obj) {
        return 13u;
    }
    const report_get_fn *vt = *(const report_get_fn *const *)orig_report_obj;
    uint32_t len = 0u;
    const uint8_t *raw = vt[0](orig_report_obj, &len);
    if (!raw || len < 10u || raw[0] != 3u) {
#ifdef STADIA_BLE_MODE
        return ((v23_ble_send_fn)STOCK_BLE_SEND_INPUT_ADDR)(hid_srv, orig_report_obj);
#else
        return 13u;
#endif
    }

    uint8_t rep[10];
    for (uint32_t i = 0; i < 10u; i++) {
        rep[i] = raw[i];
    }

    v4_on_input_tick(rep);

    proxy_report_t proxy;
    proxy.vtable = proxy_vtable;
    proxy.buf = rep;
    proxy.len = 10u;
#ifdef STADIA_BLE_MODE
    return ((v23_ble_send_fn)STOCK_BLE_SEND_INPUT_ADDR)(hid_srv, &proxy);
#else
    return ((v23_ble_send_fn)V23_BLE_SEND_INPUT_ADDR)(hid_srv, &proxy);
#endif
}

/* Hook replacing 0x60142281 at 0x00c480 (USB Input Report) */
uint32_t usb_send_input_v4(void *handle, uint32_t ep, const uint8_t *data, uint32_t len) {
    if (ep == 3u && data && len >= 10u && data[0] == 3u) {
        uint8_t rep[10];
        for (uint32_t i = 0; i < 10u; i++) {
            rep[i] = data[i];
        }
        v4_on_input_tick(rep);
        return ((v23_usb_send_fn)V23_USB_SEND_INPUT_ADDR)(handle, ep, rep, 10u);
    }
    return ((v23_usb_send_fn)V23_USB_SEND_INPUT_ADDR)(handle, ep, data, len);
}
