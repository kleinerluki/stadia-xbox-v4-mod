#include <stdint.h>

/* Verified stock + v2.3-final firmware addresses (Thumb bit 0 = 1 for functions) */
#define FW_SET_BOOT_REASON_ADDR 0x60059eb9u
#define FW_DO_REBOOT_ADDR       0x60060369u
#define FW_GET_BLE_MAC_ADDR     0x60065b85u
#define FW_KVS_GET_STR_ADDR     0x60065eb9u
#define FW_KVS_SET_STR_ADDR     0x6006615du
#define FW_BATT_UPDATE_ADDR     0x6007ffd1u
#define FW_GET_MS_ADDR          0x600d3619u
#define FW_HAPTIC_SET_DUTY_ADDR 0x600d6cf9u
#define FW_LED_SET_SOLID_ADDR   0x600d8d5bu
#define FW_DELAY_MS_ADDR        0x6013cef9u
#define V23_USB_SEND_INPUT_ADDR 0x60142281u
#define V23_BLE_SEND_INPUT_ADDR 0x601423b1u

/* Unused writable persistent string KVS key (DcsTrack, kid=10, type=0, ro=0, persist=1) */
#define KVS_KID_BT_PROFILE      10u

#define LP5562_OBJ_ADDR         0x2000a7c4u
#define HAPTICS_MOTORS_ADDR     0x2001a430u
#define LED_CTRL_ADDR           0x2001f8fcu
#define LED_ANIM_CHARGING_ADDR  0x2001c800u
#define V4_STATE_ADDR           0x2002a9c0u /* 48 bytes: 0x2002a9c0..0x2002a9ef */
#define V4_BATT_CACHE_ADDR      0x2002a9f0u /* 16 bytes: 0x2002a9f0..0x2002a9ff */
#define V4_MAGIC                0x56344d4fu /* "V4MO" */
#define V4_BATT_MAGIC           0x42415454u /* "BATT" */
#define V4_CFG_MAGIC            0x46433456u /* "V4CF" in little-endian bytes */

typedef uint32_t (*fw_set_boot_reason_fn)(uint32_t reason, uint32_t flags, uint32_t extra);
typedef void     (*fw_do_reboot_fn)(void);
typedef uint8_t *(*fw_get_ble_mac_fn)(uint8_t *out_mac);
typedef uint32_t (*fw_kvs_get_str_fn)(uint32_t kid, char *out_buf, uint32_t buf_cap);
typedef uint32_t (*fw_kvs_set_str_fn)(uint32_t kid, const char *str, uint32_t len);
typedef void     (*fw_batt_update_fn)(void *batt_srv);
typedef uint32_t (*fw_get_ms_fn)(void);
typedef uint32_t (*fw_haptic_set_duty_fn)(void *motor, uint32_t duty);
typedef uint32_t (*fw_led_set_solid_fn)(void *lp5562, uint32_t r, uint32_t a, uint32_t b, uint32_t w);
typedef void     (*fw_delay_ms_fn)(uint32_t ms);
typedef uint32_t (*v23_usb_send_fn)(void *handle, uint32_t ep, const uint8_t *data, uint32_t len);
typedef uint32_t (*v23_ble_send_fn)(void *hid_srv, void *report_obj);

typedef const uint8_t *(*report_get_fn)(void *self, uint32_t *out_len);

typedef struct {
    const report_get_fn *vtable;
    const uint8_t *buf;
    uint32_t len;
} proxy_report_t;

/* Configurable shortcut action IDs (stored in v4_cfg and patched offline by patch_v23.py / GUI) */
enum {
    ACT_NONE         = 0u, /* Disabled / No action */
    ACT_XBOX_SHARE   = 1u, /* Pass through as Xbox Share (0x00B2) */
    ACT_SNIPER       = 2u, /* Scale right-stick sensitivity while held */
    ACT_CYCLE_LED    = 3u, /* Cycle 4 LED modes (0 -> 1 -> 2 -> 3) */
    ACT_BATTERY      = 4u, /* Show live BQ2742x battery color for 2.5s */
    ACT_BT_PROFILE   = 5u, /* Switch BLE Profile 1 -> 2 -> 3 (blinks 1x/2x/3x, saves & reboots) */
    ACT_HAIR_TRIGGER = 6u, /* Toggle Hair-Triggers ON/OFF (LT/RT instant 100% pull) */
    ACT_ABXY_SWAP    = 7u, /* Toggle Nintendo/Retro A<->B & X<->Y button swap ON/OFF */
};

/*
 * 16-byte patchable configuration struct at fixed payload offset 0x30 (.rodata.v4_cfg).
 * Marked volatile so clang -Os always loads fields from flash at runtime instead of constant-folding,
 * allowing patch_v23.py and StadiaModFlasher.exe to customize shortcuts & rumble without a compiler.
 */
typedef struct {
    uint32_t magic;            /* [0..3]  0x46433456 ("V4CF") */
    uint8_t  mode2_rumble_pct; /* [4]     Physical rumble % in Mode 2 (default 55%; LED flash stays 100%) */
    uint8_t  sniper_pct;       /* [5]     Right-stick sensitivity % while Sniper held (default 50%) */
    uint8_t  hair_trig_thresh; /* [6]     Hair-trigger threshold 0..255 (default 36 = ~14%) */
    uint8_t  default_led_mode; /* [7]     Boot LED mode 0..3 (default 0 = Standard White) */
    uint8_t  slot_capture;     /* [8]     Capture button            (default: ACT_XBOX_SHARE = 1) */
    uint8_t  slot_asst_tap;    /* [9]     Assistant short tap       (default: ACT_CYCLE_LED  = 3) */
    uint8_t  slot_asst_hold;   /* [10]    Assistant hold            (default: ACT_SNIPER     = 2) */
    uint8_t  slot_cap_asst;    /* [11]    Capture + Assistant       (default: ACT_BATTERY    = 4) */
    uint8_t  slot_asst_opt;    /* [12]    Assistant + ··· (Options) (default: ACT_NONE       = 0) */
    uint8_t  slot_cap_menu;    /* [13]    Capture + ≡ (Menu)        (default: ACT_NONE       = 0) */
    uint8_t  reserved[2];      /* [14..15] Reserved (0, 0) */
} v4_config_t;

_Static_assert(sizeof(v4_config_t) == 16, "v4_config_t must be 16 bytes");

__attribute__((section(".rodata.v4_cfg"), used))
const volatile v4_config_t v4_cfg = {
    V4_CFG_MAGIC,
    55u,              /* mode2_rumble_pct: gentler 55% vibration in Mode 2 (Dark-Room Red/Orange) */
    50u,              /* sniper_pct: 50% right-stick precision */
    36u,              /* hair_trig_thresh: ~14% pull triggers 100% when toggled ON */
    0u,               /* default_led_mode: Mode 0 (Standard White) */
    ACT_XBOX_SHARE,   /* slot_capture:   Capture -> Xbox Share */
    ACT_CYCLE_LED,    /* slot_asst_tap:  Assistant short tap -> Cycle LED mode */
    ACT_SNIPER,       /* slot_asst_hold: Assistant hold -> Sniper 50% */
    ACT_BATTERY,      /* slot_cap_asst:  Capture + Assistant -> 2.5s Battery Color */
    ACT_NONE,         /* slot_asst_opt:  Assistant + ··· -> Disabled unless customized */
    ACT_NONE,         /* slot_cap_menu:  Capture + ≡ -> Disabled unless customized */
    { 0u, 0u },
};

/* 48-byte state block at 0x2002a9c0..0x2002a9ef */
typedef struct {
    uint32_t magic;
    uint32_t last_input_ms;
    uint32_t connect_ms;
    uint32_t last_led_ms;
    uint32_t asst_down_ms;
    uint32_t feedback_until_ms;
    uint32_t batt_until_ms;
    uint8_t  led_mode;         /* 0=StandardWhite, 1=Rumble+Trig, 2=RumbleOnly, 3=StealthOff */
    uint8_t  led_initialized;
    uint8_t  last_r;
    uint8_t  last_a;
    uint8_t  last_w;
    uint8_t  env_r;
    uint8_t  env_a;
    uint8_t  asst_prev;
    uint8_t  asst_moved;
    uint8_t  combo_ca_prev;    /* Capture + Assistant */
    uint8_t  combo_ao_prev;    /* Assistant + ··· (Options) */
    uint8_t  combo_cm_prev;    /* Capture + ≡ (Menu) */
    uint8_t  cap_prev;
    uint8_t  cap_moved;
    uint8_t  hair_trig_on;
    uint8_t  abxy_swap_on;
    uint8_t  blink_total;      /* 0 = solid mode feedback, 1..3 = multi-blink feedback */
    uint8_t  blink_r;
    uint8_t  blink_a;
    uint8_t  blink_w;
} v4_state_t;

_Static_assert(sizeof(v4_state_t) == 48, "v4_state_t must be 48 bytes");

/* 16-byte battery cache at 0x2002a9f0..0x2002a9ff (populated by battery_poll_v4 at boot & every poll) */
typedef struct {
    uint32_t magic;
    uint32_t batt_srv;         /* Live battery_service* passed to 0x6007ffd0 */
    uint16_t soc;              /* Last read BQ2742x StateOfCharge (0..100, or 0xFFFF) */
    uint16_t pad;
    uint32_t chg;              /* Last read USB charge state (0=none, 1/2=charging, 3=full) */
} v4_batt_cache_t;

static inline uint32_t fw_get_ms(void) {
    return ((fw_get_ms_fn)FW_GET_MS_ADDR)();
}

static inline void fw_delay_ms(uint32_t ms) {
    ((fw_delay_ms_fn)FW_DELAY_MS_ADDR)(ms);
}

static inline void fw_led_set_solid(uint8_t r, uint8_t a, uint8_t w) {
    ((fw_led_set_solid_fn)FW_LED_SET_SOLID_ADDR)((void *)LP5562_OBJ_ADDR, r, a, 0u, w);
}

/* Read persisted BLE profile index (0, 1, or 2) from KVS kid=10 ("V4P0".."V4P2"); defaults to 0 */
static uint32_t v4_get_bt_profile(void) {
    char buf[8];
    for (uint32_t i = 0u; i < sizeof(buf); i++) {
        buf[i] = '\0';
    }
    if (((fw_kvs_get_str_fn)FW_KVS_GET_STR_ADDR)(KVS_KID_BT_PROFILE, buf, sizeof(buf)) == 0u &&
        buf[0] == 'V' && buf[1] == '4' && buf[2] == 'P') {
        uint32_t slot = (uint32_t)(uint8_t)(buf[3] - '0');
        if (slot <= 2u) {
            return slot;
        }
    }
    return 0u;
}

/*
 * Switch to next Bluetooth device profile (Profile 1 -> 2 -> 3 -> 1), persist in KVS flash,
 * blink LED ring (1x White = Profile 1, 2x Orange = Profile 2, 3x Red = Profile 3),
 * and reboot directly back into active wireless mode (reason=7 wakes immediately on battery).
 */
static void v4_switch_bt_profile(void) {
    uint32_t next = (v4_get_bt_profile() + 1u) % 3u;
    char tag[5];
    tag[0] = 'V';
    tag[1] = '4';
    tag[2] = 'P';
    tag[3] = (char)('0' + next);
    tag[4] = '\0';
    ((fw_kvs_set_str_fn)FW_KVS_SET_STR_ADDR)(KVS_KID_BT_PROFILE, tag, 4u);

    uint8_t br = 0u, ba = 0u, bw = 0u;
    if (next == 0u) {
        bw = 220u;                /* Profile 1: 1x Crisp White */
    } else if (next == 1u) {
        br = 45u; ba = 255u;      /* Profile 2: 2x Vivid Orange */
    } else {
        br = 255u;                /* Profile 3: 3x Vivid Red */
    }

    fw_led_set_solid(0u, 0u, 0u);
    fw_delay_ms(90u);
    for (uint32_t i = 0u; i <= next; i++) {
        fw_led_set_solid(br, ba, bw);
        fw_delay_ms(160u);
        fw_led_set_solid(0u, 0u, 0u);
        fw_delay_ms(130u);
    }

    ((fw_set_boot_reason_fn)FW_SET_BOOT_REASON_ADDR)(7u, 0u, 0u);
    ((fw_do_reboot_fn)FW_DO_REBOOT_ADDR)();
}

/*
 * Map live BQ2742x battery percentage (0..100%) to Stadia's R/Amber/White LP5562 ring:
 *   75-100% (or Full) : Crisp White
 *   40-74%            : Warm White / Light Amber
 *   15-39%            : Pure Orange / Amber
 *   0-14%             : Vivid Red
 */
static void v4_battery_color(uint32_t scale, uint8_t *out_r, uint8_t *out_a, uint8_t *out_w, uint8_t *is_low) {
    const volatile v4_batt_cache_t *bc = (const volatile v4_batt_cache_t *)V4_BATT_CACHE_ADDR;
    uint16_t soc = 0xffffu;
    uint32_t chg = 0u;
    if (bc->magic == V4_BATT_MAGIC && bc->batt_srv != 0u) {
        const volatile uint8_t *srv = (const volatile uint8_t *)bc->batt_srv;
        soc = *(const volatile uint16_t *)(srv + 0x180u);
        chg = *(const volatile uint32_t *)(srv + 0x184u);
    }

    uint32_t r = 0u, a = 0u, w = 0u;
    uint8_t low = 0u;

    if (chg == 3u || soc == 0xffffu || soc >= 75u) {
        w = 255u;
    } else if (soc >= 40u) {
        a = 180u;
        w = 140u;
    } else if (soc >= 15u) {
        r = 55u;
        a = 255u;
    } else {
        r = 255u;
        low = 1u;
    }

    *out_r = (uint8_t)((r * scale) / 255u);
    *out_a = (uint8_t)((a * scale) / 255u);
    *out_w = (uint8_t)((w * scale) / 255u);
    if (is_low) {
        *is_low = low;
    }
}

/* True only when controller is OFF & charging (no active input reports) */
static uint8_t v4_no_active_input(void) {
    const volatile v4_state_t *st = (const volatile v4_state_t *)V4_STATE_ADDR;
    if (st->magic == V4_MAGIC && (fw_get_ms() - st->last_input_ms) < 3000u) {
        return 0u;
    }
    return 1u;
}

static uint8_t v4_is_off_charging(void) {
    if (!v4_no_active_input()) {
        return 0u;
    }
    uint32_t prio = *(const volatile uint32_t *)(LED_CTRL_ADDR + 0x94u);
    if (prio < 16u) {
        uint32_t cur_anim = *(const volatile uint32_t *)(LED_CTRL_ADDR + 0x9cu + (prio << 4));
        if (cur_anim == LED_ANIM_CHARGING_ADDR) {
            return 1u;
        }
    }
    return 0u;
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
        st->led_mode = v4_cfg.default_led_mode & 3u;
        st->last_r = 0xffu;
        st->last_a = 0xffu;
        st->last_w = 0xffu;
    }
    return st;
}

static void v4_start_blinks(v4_state_t *st, uint32_t now, uint8_t count, uint8_t r, uint8_t a, uint8_t w) {
    st->blink_total = count;
    st->blink_r = r;
    st->blink_a = a;
    st->blink_w = w;
    st->batt_until_ms = 0u;
    st->feedback_until_ms = now + 80u + ((uint32_t)count * 240u);
    if (st->feedback_until_ms == 0u) {
        st->feedback_until_ms = 1u;
    }
    st->led_initialized = 0u;
}

/* Execute a one-shot action triggered by a button tap, hold threshold, or 2-button combo */
static uint8_t v4_trigger_action(v4_state_t *st, uint32_t now, uint8_t act) {
    switch (act) {
        case ACT_CYCLE_LED:
            st->led_mode = (uint8_t)((st->led_mode + 1u) & 3u);
            st->blink_total = 0u;
            st->feedback_until_ms = now + 260u;
            if (st->feedback_until_ms == 0u) {
                st->feedback_until_ms = 1u;
            }
            st->batt_until_ms = 0u;
            st->led_initialized = 0u;
            return 1u;

        case ACT_BATTERY:
            st->batt_until_ms = now + 2500u;
            if (st->batt_until_ms == 0u) {
                st->batt_until_ms = 1u;
            }
            st->feedback_until_ms = 0u;
            return 1u;

        case ACT_BT_PROFILE:
            v4_switch_bt_profile();
            return 1u;

        case ACT_HAIR_TRIGGER:
            st->hair_trig_on = st->hair_trig_on ? 0u : 1u;
            if (st->hair_trig_on) {
                v4_start_blinks(st, now, 2u, 0u, 240u, 0u);   /* ON:  2x Bright Amber */
            } else {
                v4_start_blinks(st, now, 1u, 0u, 0u, 110u);   /* OFF: 1x Soft White */
            }
            return 1u;

        case ACT_ABXY_SWAP:
            st->abxy_swap_on = st->abxy_swap_on ? 0u : 1u;
            if (st->abxy_swap_on) {
                v4_start_blinks(st, now, 2u, 220u, 140u, 0u); /* ON:  2x Red-Amber */
            } else {
                v4_start_blinks(st, now, 1u, 0u, 0u, 110u);   /* OFF: 1x Soft White */
            }
            return 1u;

        default:
            return 0u;
    }
}

static void v4_apply_sniper(uint8_t rep[10]) {
    int32_t dx = (int32_t)rep[6] - 128;
    int32_t dy = (int32_t)rep[7] - 128;
    int32_t pct = (int32_t)v4_cfg.sniper_pct;
    rep[6] = (uint8_t)(128 + ((dx * pct) / 100));
    rep[7] = (uint8_t)(128 + ((dy * pct) / 100));
}

/*
 * Runs on every input report inside FreeRTOS input_task (safe for mutex-locked I2C & KVS):
 *  - Evaluates the 6 configurable shortcut slots (defaulting to familiar v4.5 shortcuts when untouched)
 *  - Applies Sniper stick scaling, optional Hair-Triggers, and optional Nintendo/Retro ABXY swap
 *  - Drives the 25Hz Rumble + Trigger Reactive LP5562 LED ring (with 100% LED sensitivity in Mode 2)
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
        st->cap_prev = 0u;
        st->cap_moved = 0u;
        st->combo_ca_prev = 0u;
        st->combo_ao_prev = 0u;
        st->combo_cm_prev = 0u;
        st->batt_until_ms = 0u;
    }
    st->last_input_ms = now;

    /* Read physical button states before we clear/remap Capture (bit 0) */
    uint8_t cap  = (rep[2] & 0x01u) ? 1u : 0u;
    uint8_t asst = (rep[2] & 0x02u) ? 1u : 0u;
    uint8_t menu = (rep[2] & 0x20u) ? 1u : 0u; /* ≡ Menu */
    uint8_t opt  = (rep[2] & 0x40u) ? 1u : 0u; /* ··· View/Options */

    /* Load configured slot actions from flash config struct */
    uint8_t act_cap       = v4_cfg.slot_capture;
    uint8_t act_asst_tap  = v4_cfg.slot_asst_tap;
    uint8_t act_asst_hold = v4_cfg.slot_asst_hold;
    uint8_t act_cap_asst  = v4_cfg.slot_cap_asst;
    uint8_t act_asst_opt  = v4_cfg.slot_asst_opt;
    uint8_t act_cap_menu  = v4_cfg.slot_cap_menu;

    /* Clear Xbox Share bit by default; re-asserted below only when an active slot maps to ACT_XBOX_SHARE */
    rep[2] &= (uint8_t)~0x01u;

    uint8_t force_led = 0u;
    uint8_t sniper_active = 0u;

    /* 1. Evaluate enabled 2-button combos (disabled combos never intercept Options/Menu!) */
    uint8_t combo_ca = (act_cap_asst != ACT_NONE && cap && asst) ? 1u : 0u;
    uint8_t combo_ao = (act_asst_opt != ACT_NONE && asst && opt) ? 1u : 0u;
    uint8_t combo_cm = (act_cap_menu != ACT_NONE && cap && menu) ? 1u : 0u;

    if (combo_ca) {
        st->asst_moved = 1u;
        st->cap_moved = 1u;
        if (act_cap_asst == ACT_SNIPER) {
            sniper_active = 1u;
        } else if (act_cap_asst == ACT_XBOX_SHARE) {
            rep[2] |= 0x01u;
        } else if (!st->combo_ca_prev) {
            force_led |= v4_trigger_action(st, now, act_cap_asst);
        }
    }
    st->combo_ca_prev = combo_ca;

    if (combo_ao) {
        rep[2] &= (uint8_t)~0x40u; /* Suppress ··· Options pass-through while combo held */
        st->asst_moved = 1u;
        if (act_asst_opt == ACT_SNIPER) {
            sniper_active = 1u;
        } else if (act_asst_opt == ACT_XBOX_SHARE) {
            rep[2] |= 0x01u;
        } else if (!st->combo_ao_prev) {
            force_led |= v4_trigger_action(st, now, act_asst_opt);
        }
    }
    st->combo_ao_prev = combo_ao;

    if (combo_cm) {
        rep[2] &= (uint8_t)~0x20u; /* Suppress ≡ Menu pass-through while combo held */
        st->cap_moved = 1u;
        if (act_cap_menu == ACT_SNIPER) {
            sniper_active = 1u;
        } else if (act_cap_menu == ACT_XBOX_SHARE) {
            rep[2] |= 0x01u;
        } else if (!st->combo_cm_prev) {
            force_led |= v4_trigger_action(st, now, act_cap_menu);
        }
    }
    st->combo_cm_prev = combo_cm;

    uint8_t any_cap_combo  = (combo_ca || combo_cm) ? 1u : 0u;
    uint8_t any_asst_combo = (combo_ca || combo_ao) ? 1u : 0u;

    /* 2. Capture button single/hold slot */
    if (cap && !st->cap_prev) {
        st->cap_moved = any_cap_combo;
    }
    if (cap && !any_cap_combo) {
        if (act_cap == ACT_XBOX_SHARE) {
            rep[2] |= 0x01u;
        } else if (act_cap == ACT_SNIPER) {
            sniper_active = 1u;
        }
    } else if (!cap && st->cap_prev) {
        if (!st->cap_moved && act_cap != ACT_XBOX_SHARE && act_cap != ACT_SNIPER) {
            force_led |= v4_trigger_action(st, now, act_cap);
        }
    }
    st->cap_prev = cap;

    /* 3. Assistant button tap (<280ms) & hold slot */
    if (asst && !st->asst_prev) {
        st->asst_down_ms = now;
        st->asst_moved = any_asst_combo;
    }
    if (asst && !any_asst_combo) {
        if (act_asst_hold == ACT_SNIPER) {
            int32_t dx = (int32_t)rep[6] - 128;
            int32_t dy = (int32_t)rep[7] - 128;
            if (dx < -28 || dx > 28 || dy < -28 || dy > 28) {
                st->asst_moved = 1u;
            }
            sniper_active = 1u;
        } else if (act_asst_hold == ACT_XBOX_SHARE) {
            if (act_asst_tap == ACT_NONE || (now - st->asst_down_ms) >= 280u) {
                rep[2] |= 0x01u;
                st->asst_moved = 1u;
            }
        } else if (act_asst_hold != ACT_NONE && !st->asst_moved && (now - st->asst_down_ms) >= 450u) {
            st->asst_moved = 1u;
            force_led |= v4_trigger_action(st, now, act_asst_hold);
        }
    } else if (!asst && st->asst_prev) {
        uint32_t held_ms = now - st->asst_down_ms;
        if (held_ms < 280u && !st->asst_moved) {
            if (act_asst_tap != ACT_XBOX_SHARE && act_asst_tap != ACT_SNIPER) {
                force_led |= v4_trigger_action(st, now, act_asst_tap);
            }
        }
    }
    st->asst_prev = asst;

    /* 4. Apply input modifiers (Sniper right-stick scaling, Hair-Triggers, Retro ABXY swap) */
    if (sniper_active) {
        v4_apply_sniper(rep);
    }
    if (st->hair_trig_on) {
        uint8_t thr = v4_cfg.hair_trig_thresh;
        if (rep[8] >= thr) rep[8] = 255u;
        if (rep[9] >= thr) rep[9] = 255u;
    }
    if (st->abxy_swap_on) {
        /* Swap A (bit 6) <-> B (bit 5) and X (bit 4) <-> Y (bit 3) in rep[3] */
        uint8_t b3 = rep[3];
        uint8_t swapped = (uint8_t)(b3 & ~0x78u);
        if (b3 & 0x40u) swapped |= 0x20u;
        if (b3 & 0x20u) swapped |= 0x40u;
        if (b3 & 0x10u) swapped |= 0x08u;
        if (b3 & 0x08u) swapped |= 0x10u;
        rep[3] = swapped;
    }

    /* 5. Rate-limited 25Hz (40ms) LP5562 LED update */
    if (!force_led && (now - st->last_led_ms) < 40u) {
        return;
    }
    st->last_led_ms = now;

    /* Live unscaled motor values at 0x2001a430 (Mode 2 keeps 100% LED flash even at reduced vibration!) */
    const volatile uint16_t *live_motors = (const volatile uint16_t *)HAPTICS_MOTORS_ADDR;
    uint32_t m_left  = (uint32_t)(live_motors[0] >> 8);  /* 0..255 heavy motor */
    uint32_t m_right = (uint32_t)(live_motors[1] >> 8);  /* 0..255 crisp motor */

    /* Wait 700ms after connect before taking over idle LED (unless rumble, battery check, or action occurs) */
    if (!force_led && !st->led_initialized && st->batt_until_ms == 0u && st->feedback_until_ms == 0u &&
        m_left == 0u && m_right == 0u && (now - st->connect_ms) < 700u) {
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
    uint8_t sniper_vis = (sniper_active && (!asst || (now - st->asst_down_ms) >= 160u)) ? 1u : 0u;
    uint8_t batt_vis = (st->batt_until_ms != 0u && (int32_t)(now - st->batt_until_ms) < 0) ? 1u : 0u;
    if (!batt_vis) {
        st->batt_until_ms = 0u;
    }

    /* In Mode 0 (Standard-Licht) on fresh boot/connect, leave Google's native white untouched until interacted with */
    if (st->led_mode == 0u && !st->led_initialized && !force_led && !sniper_vis && !batt_vis && st->feedback_until_ms == 0u) {
        return;
    }

    if (batt_vis) {
        /* 2.5s Battery level color readout with brief 120ms dark start/end blink so White is unmistakable in Mode 0 */
        uint32_t rem = st->batt_until_ms - now;
        if (rem > 2380u || rem < 120u) {
            out_r = 0u; out_a = 0u; out_w = 0u;
        } else {
            uint8_t is_low = 0u;
            v4_battery_color(255u, &out_r, &out_a, &out_w, &is_low);
            if (is_low) {
                uint32_t phase = now & 511u;
                uint32_t tri = (phase < 256u) ? phase : (511u - phase);
                out_r = (uint8_t)(110u + ((tri * 145u) >> 8));
            }
        }
    } else if (st->feedback_until_ms != 0u && (int32_t)(now - st->feedback_until_ms) < 0) {
        if (st->blink_total != 0u) {
            /* Multi-blink toggle confirmation (80ms dark lead-in, then N x [140ms ON + 100ms OFF]) */
            uint32_t rem = st->feedback_until_ms - now;
            uint32_t body = (uint32_t)st->blink_total * 240u;
            if (rem <= body && (rem % 240u) >= 100u) {
                out_r = st->blink_r;
                out_a = st->blink_a;
                out_w = st->blink_w;
            }
        } else {
            /* Brief 260ms LED-mode switch visual confirmation */
            switch (st->led_mode) {
                case 0u: out_r = 0u;   out_a = 0u;   out_w = 180u; break; /* Standard White: Clean White */
                case 1u: out_r = 210u; out_a = 210u; out_w = 0u;   break; /* Rumble+Trigger: Red+Amber */
                case 2u: out_r = 220u; out_a = 0u;   out_w = 0u;   break; /* Rumble-Only: Pure Red */
                default: out_r = 0u;   out_a = 64u;  out_w = 0u;   break; /* Stealth Off: Brief dim Amber */
            }
        }
    } else {
        st->feedback_until_ms = 0u;
        st->blink_total = 0u;
        switch (st->led_mode) {
            case 0u:
                /* Mode 0 (Default on power-on): Matches Google's normal steady white (W=100) */
                out_r = 0u;
                out_a = sniper_vis ? 70u : 0u;
                out_w = 100u;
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
                /* Mode 2: Rumble-Only (Dark room: OFF when idle, flashes Red/Amber on rumble, reduced physical vibration) */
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

/*
 * Hook at 0x60065954 (Left motor) & 0x60065966 (Right motor), replacing bl 0x600d6cf8:
 * Reduces physical vibration in Mode 2 (Dark-Room Red/Orange Rumble-Only) to v4_cfg.mode2_rumble_pct
 * (default 55%) while keeping 0x2001a430 unscaled so LED rumble reactivity stays at 100%!
 */
uint32_t haptic_set_duty_v4(void *motor, uint32_t duty) {
    const volatile v4_state_t *st = (const volatile v4_state_t *)V4_STATE_ADDR;
    if (duty != 0u && st->magic == V4_MAGIC && st->led_mode == 2u) {
        uint32_t pct = v4_cfg.mode2_rumble_pct;
        if (pct < 100u) {
            duty = (duty * pct) / 100u;
        }
    }
    return ((fw_haptic_set_duty_fn)FW_HAPTIC_SET_DUTY_ADDR)(motor, duty);
}

/*
 * Hook at 0x6005a758 & 0x6007188a, replacing bl 0x60065b84 (GetRandomBleMac):
 * Offsets LSB of the controller's Random Static BLE MAC for Profile 2 (slot=1) and Profile 3 (slot=2),
 * leaving Profile 1 (slot=0, default) 100% untouched so existing pairings keep working seamlessly.
 */
uint8_t *get_random_ble_mac_v4(uint8_t *out_mac) {
    uint8_t *ret = ((fw_get_ble_mac_fn)FW_GET_BLE_MAC_ADDR)(out_mac);
    if (out_mac) {
        uint32_t slot = v4_get_bt_profile();
        if (slot != 0u) {
            out_mac[0] ^= (uint8_t)slot;
        }
    }
    return ret;
}

/* Hook at 0x600d7c94 (replacing bl 0x600d8d5a): tint stock Charging LED immediately by battery % */
uint32_t led_set_solid_v4(void *lp5562, uint32_t r, uint32_t a, uint32_t b, uint32_t w) {
    const volatile v4_batt_cache_t *bc = (const volatile v4_batt_cache_t *)V4_BATT_CACHE_ADDR;
    uint8_t is_stock_charge_orange = (r == 0u && a == 100u && b == 0u && w == 0u &&
                                      bc->magic == V4_BATT_MAGIC && bc->chg != 0u && v4_no_active_input()) ? 1u : 0u;
    if ((r | a | w) != 0u && (is_stock_charge_orange || v4_is_off_charging())) {
        uint8_t cr = 0u, ca = 0u, cw = 0u;
        v4_battery_color(120u, &cr, &ca, &cw, (uint8_t *)0);
        r = cr;
        a = ca;
        b = 0u;
        w = cw;
    }
    return ((fw_led_set_solid_fn)FW_LED_SET_SOLID_ADDR)(lp5562, r, a, b, w);
}

/* Hook at 0x6005acfa (replacing bl 0x6007ffd0): capture live battery_service* & refresh off-state charging LED */
void battery_poll_v4(void *batt_srv) {
    ((fw_batt_update_fn)FW_BATT_UPDATE_ADDR)(batt_srv);
    if (batt_srv) {
        volatile v4_batt_cache_t *bc = (volatile v4_batt_cache_t *)V4_BATT_CACHE_ADDR;
        const volatile uint8_t *srv = (const volatile uint8_t *)batt_srv;
        bc->batt_srv = (uint32_t)batt_srv;
        bc->soc = *(const volatile uint16_t *)(srv + 0x180u);
        bc->chg = *(const volatile uint32_t *)(srv + 0x184u);
        bc->magic = V4_BATT_MAGIC;
    }
    if (v4_is_off_charging()) {
        uint8_t cr = 0u, ca = 0u, cw = 0u;
        v4_battery_color(120u, &cr, &ca, &cw, (uint8_t *)0);
        fw_led_set_solid(cr, ca, cw);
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
