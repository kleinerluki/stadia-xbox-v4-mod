#!/usr/bin/env python3
"""
Standalone zero-dependency patcher for Stadia Xbox Controller Firmware v2.3-final.bin.
Produces v2.3-xbox-v4.6-mod.bin locally without requiring an ARM compiler.

Usage:
    python patch_v23.py v2.3-final.bin [output.bin] [--stick-dz 6.0] [--trigger-dz 2.5]
                        [--mode2-rumble 55] [--ble-poll-ms 2]
                        [--keep-service-changed] [--no-connect-only-adv]
                        [--slot-capture xbox_share] [--slot-asst-tap cycle_led] ...

Built from src/stadia_v4_mod.c + src/stadia_v4_stubs.s (100% open-source payload).
No Google or wxl0055 firmware binaries are distributed by this repository.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import struct
import sys

V23_FINAL_SHA256 = "50f9bbc3decbc805a8912b709b20ef839e2ec90b769bdc4c2ec40b1aa01e421e"
DEFAULT_OUT_SHA256 = "4eb5810669320b589eb8491ccee31c75dbe65b4638c020c990fbb2b022436643"
TESLA_OUT_SHA256 = "afb3cba9eb488f21faff0b896a466703c4decb9f7f8f765edea17b3ed426f019"
PAYLOAD_OFF = 0x106120
V4_CFG_REL_OFF = 0x30

# Action IDs matching enum in src/stadia_v4_mod.c
ACTION_IDS: dict[str, int] = {
    "none": 0,
    "xbox_share": 1,
    "sniper": 2,
    "cycle_led": 3,
    "battery": 4,
    "bt_pair": 5,
    "hair_trigger": 6,
    "abxy_swap": 7,
}

DEFAULT_SHORTCUTS: dict[str, int] = {
    "capture": ACTION_IDS["xbox_share"],
    "asst_tap": ACTION_IDS["cycle_led"],
    "asst_hold": ACTION_IDS["sniper"],
    "cap_asst": ACTION_IDS["battery"],
    "asst_opt": ACTION_IDS["none"],
    "cap_menu": ACTION_IDS["none"],
}

# Compiled open-source Thumb-2 payload from src/stadia_v4_mod.c + src/stadia_v4_stubs.s (3064 bytes)
PAYLOAD_B64 = (
    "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"
)

# Fixed binary hooks & BLE/GATT/QoL patches (file_offset, expected_hex, replacement_hex, description)
FIXED_PATCHES = [
    (0x00c1d8, "b1231460",     "c1641460",     "BLE SendInput -> ble_send_input_v4"),
    (0x00c480, "81221460",     "e16b1460",     "USB SendInput -> usb_send_input_v4"),
    (0x097c94, "01f061f8",     "6ef0fefa",     "Off-state Charging LED -> led_set_solid_v4"),
    (0x01acfa, "25f069f9",     "ebf0a7fb",     "Battery poll Charging LED -> battery_poll_v4"),
    (0x025954, "71f0d0f9",     "e0f07cfc",     "Left haptic motor -> haptic_set_duty_v4 (Mode-2 scaling)"),
    (0x025966, "71f0c7f9",     "e0f073fc",     "Right haptic motor -> haptic_set_duty_v4 (Mode-2 scaling)"),
    (0x0294e8, "23f04003",     "23f00803",     "ADV_IND: keep 0x1812 HID UUID + Flags, strip TxPower"),
    (0x029468, "23f00203",     "dcf093fe",     "SCAN_RSP: strip Flags, TxPower, duplicate Appearance"),
    (0x040f10, "fff7a6ff",     "c5f028f9",     "SCAN_RSP: set name 'Xbox Wireless Controller'"),
    (0x041034, "2846",         "2de0",         "GAP 0x2A00: skip -XXXX suffix"),
    (0x0410b0, "07631260",     "20611460",     "GAP 0x2A00: name -> 'Xbox Wireless Controller'"),
    (0x041144, "7760dcf77dfc", "00bfc5f01cf8", "ADV_IND: omit name, add MS Mfr Data 06 FF 06 00 03 00 80"),
    (0x041c28, "1a651260",     "3c611460",     "DIS 0x2A29 Manufacturer -> 'Microsoft'"),
    (0x041ae4, "c4f81431",     "c4f05cfb",     "DIS 0x2A24 Model Number -> '1914'"),
    (0x0cb22c, "08",           "0c",           "GATT 0x2A4C HID Control Point -> Write | WriteNoRsp"),
    (0x0cb31c, "0a",           "0e",           "GATT 0x2A4E Protocol Mode -> Read | Write | WriteNoRsp"),
    (0x0c40c8, "88130000",     "d0070000",     "KVS JoyEndDzMilli: 5.0% -> 2.0%"),
    (0x0c4008, "88130000",     "d0070000",     "KVS TrPullDzMilli: 5.0% -> 2.0%"),
    (0x0c41a8, "00000000",     "01000000",     "KVS SupportNoBat: 0 -> 1 (USB works without battery)"),
    (0x0c3f88, "01000000",     "00000000",     "KVS BugReportCombo: 1 -> 0"),
]

# Optional reconnect fixes (both enabled by default; Tesla needs suppress_service_changed=False)
CONNECT_ONLY_ADV_PATCH = (
    0x0412a2, "80f0dbf9", "c4f081ff",
    "Connect-only ADV/SCAN_RSP fix (Issue #2 by audioslayer)"
)

SUPPRESS_SERVICE_CHANGED_PATCHES = [
    (0x06db42, "45f09cfd", "00bf00bf", "gatt_send_srv_chg_ind: NOP GATTS_HandleValueIndication (PR #1)"),
    (0x06f04a, "44f018fb", "00bf00bf", "gatts_chk_pending_ind: NOP GATTS_HandleValueIndication (PR #1)"),
]


def _resolve_action(val: int | str) -> int:
    if isinstance(val, int):
        if 0 <= val <= 7:
            return val
        raise ValueError(f"Action ID out of range (0..7): {val}")
    key = val.strip().lower()
    if key == "bt_profile":
        key = "bt_pair"
    if key not in ACTION_IDS:
        raise ValueError(f"Unknown shortcut action '{val}'. Valid: {', '.join(ACTION_IDS)}")
    return ACTION_IDS[key]


def apply_patch(fw: bytearray, off: int, expected: bytes, new: bytes, desc: str) -> None:
    actual = bytes(fw[off:off + len(expected)])
    if actual != expected:
        raise RuntimeError(
            f"Unexpected bytes at 0x{off:06x} ({desc}): got {actual.hex()}, expected {expected.hex()}"
        )
    fw[off:off + len(new)] = new


def patch_firmware_bytes(
    data: bytes,
    stick_dz: float = 6.0,
    trigger_dz: float = 2.5,
    connect_only_adv: bool = True,
    suppress_service_changed: bool = True,
    mode2_rumble_pct: int = 55,
    ble_poll_ms: int = 2,
    shortcuts: dict[str, int | str] | None = None,
) -> tuple[bytes, str]:
    """Patch unmodified v2.3-final.bin bytes and return (patched_bytes, sha256_hex)."""
    if not (1.0 <= stick_dz <= 25.0):
        raise ValueError("Stick deadzone must be between 1.0% and 25.0%")
    if not (0.5 <= trigger_dz <= 20.0):
        raise ValueError("Trigger deadzone must be between 0.5% and 20.0%")
    if not (0 <= int(mode2_rumble_pct) <= 100):
        raise ValueError("Mode-2 rumble strength must be between 0% and 100%")
    if ble_poll_ms not in (1, 2, 4):
        raise ValueError("ble_poll_ms must be 1 (1000 Hz), 2 (500 Hz), or 4 (250 Hz stock)")

    in_sha = hashlib.sha256(data).hexdigest()
    if in_sha != V23_FINAL_SHA256:
        raise ValueError(
            f"Input SHA-256 mismatch!\n"
            f"  Got     : {in_sha}\n"
            f"  Expected: {V23_FINAL_SHA256} (unmodified wxl0055 v2.3-final.bin)"
        )

    payload = bytearray(base64.b64decode(PAYLOAD_B64))
    if payload[V4_CFG_REL_OFF:V4_CFG_REL_OFF + 4] != b"V4CF":
        raise RuntimeError("Corrupted embedded payload: missing V4CF config header.")

    slots = dict(DEFAULT_SHORTCUTS)
    if shortcuts:
        for k, v in shortcuts.items():
            if k not in slots:
                raise ValueError(f"Unknown shortcut slot '{k}'")
            slots[k] = _resolve_action(v)

    payload[V4_CFG_REL_OFF + 4] = int(mode2_rumble_pct)
    payload[V4_CFG_REL_OFF + 8] = slots["capture"]
    payload[V4_CFG_REL_OFF + 9] = slots["asst_tap"]
    payload[V4_CFG_REL_OFF + 10] = slots["asst_hold"]
    payload[V4_CFG_REL_OFF + 11] = slots["cap_asst"]
    payload[V4_CFG_REL_OFF + 12] = slots["asst_opt"]
    payload[V4_CFG_REL_OFF + 13] = slots["cap_menu"]

    fw = bytearray(data)
    if fw[PAYLOAD_OFF:PAYLOAD_OFF + len(payload)] != b"\xff" * len(payload):
        raise RuntimeError("Target flash payload region is not empty (0xFF).")
    fw[PAYLOAD_OFF:PAYLOAD_OFF + len(payload)] = payload

    for off, exp_hex, new_hex, desc in FIXED_PATCHES:
        apply_patch(fw, off, bytes.fromhex(exp_hex), bytes.fromhex(new_hex), desc)

    if connect_only_adv:
        off, exp_hex, new_hex, desc = CONNECT_ONLY_ADV_PATCH
        apply_patch(fw, off, bytes.fromhex(exp_hex), bytes.fromhex(new_hex), desc)

    if suppress_service_changed:
        for off, exp_hex, new_hex, desc in SUPPRESS_SERVICE_CHANGED_PATCHES:
            apply_patch(fw, off, bytes.fromhex(exp_hex), bytes.fromhex(new_hex), desc)

    stick_milli = int(round(stick_dz * 1000))
    trig_milli = int(round(trigger_dz * 1000))
    trig_adj_milli = max(trig_milli + 1500, 4000)

    apply_patch(fw, 0x0c40a8, struct.pack("<I", 12500), struct.pack("<I", stick_milli),
                f"KVS JoyMidDzMilli -> {stick_dz:.1f}%")
    apply_patch(fw, 0x0c3fe8, struct.pack("<I", 10000), struct.pack("<I", trig_milli),
                f"KVS TrRestDzMilli -> {trigger_dz:.1f}%")
    apply_patch(fw, 0x0c4048, struct.pack("<I", 10000), struct.pack("<I", trig_adj_milli),
                f"KVS TrRestDzAdjMl -> {trig_adj_milli / 1000:.1f}%")
    apply_patch(fw, 0x0c40e8, struct.pack("<I", 4), struct.pack("<I", ble_poll_ms),
                f"KVS HidPollMs -> {ble_poll_ms} ms ({1000 // ble_poll_ms} Hz)")

    out_bytes = bytes(fw)
    out_sha = hashlib.sha256(out_bytes).hexdigest()
    return out_bytes, out_sha


def main() -> None:
    action_choices = list(ACTION_IDS.keys())
    tap_choices = [k for k in action_choices if k not in ("xbox_share", "sniper")]

    parser = argparse.ArgumentParser(
        description="Patch wxl0055 v2.3-final.bin into v2.3-xbox-v4.6-mod.bin (no compiler needed)."
    )
    parser.add_argument("input", help="Path to unmodified v2.3-final.bin")
    parser.add_argument("output", nargs="?", default="v2.3-xbox-v4.6-mod.bin", help="Output .bin path")
    parser.add_argument("--stick-dz", type=float, default=6.0,
                        help="Inner stick deadzone in percent (default: 6.0, stock: 12.5)")
    parser.add_argument("--trigger-dz", type=float, default=2.5,
                        help="Resting trigger deadzone in percent (default: 2.5, stock: 10.0)")
    parser.add_argument("--mode2-rumble", type=int, default=55,
                        help="Physical vibration strength %% in LED Mode 2 (default: 55, range: 0..100)")
    parser.add_argument("--ble-poll-ms", type=int, choices=[1, 2, 4], default=2,
                        help="Bluetooth internal input polling interval in ms (1=1000Hz, 2=500Hz default, 4=250Hz stock)")
    parser.add_argument("--keep-service-changed", action="store_true",
                        help="Keep GATT Service Changed indications (use for Tesla; default suppresses for Android TV 12)")
    parser.add_argument("--no-connect-only-adv", action="store_true",
                        help="Disable connect-only ADV/SCAN_RSP fix (reverts to stock blank reconnect advertising)")

    # Configurable shortcut slots (default to familiar v4.5 layout when omitted)
    parser.add_argument("--slot-capture", choices=action_choices, default="xbox_share",
                        help="Capture button action (default: xbox_share)")
    parser.add_argument("--slot-asst-tap", choices=tap_choices, default="cycle_led",
                        help="Assistant short-tap action (default: cycle_led)")
    parser.add_argument("--slot-asst-hold", choices=action_choices, default="sniper",
                        help="Assistant hold action (default: sniper)")
    parser.add_argument("--slot-cap-asst", choices=action_choices, default="battery",
                        help="Capture + Assistant combo action (default: battery)")
    parser.add_argument("--slot-asst-opt", choices=action_choices, default="none",
                        help="Assistant + ··· (Options) combo action (default: none)")
    parser.add_argument("--slot-cap-menu", choices=action_choices, default="none",
                        help="Capture + ≡ (Menu) combo action (default: none)")
    args = parser.parse_args()

    with open(args.input, "rb") as f:
        data = f.read()

    connect_only_adv = not args.no_connect_only_adv
    suppress_srv_chg = not args.keep_service_changed
    shortcuts = {
        "capture": args.slot_capture,
        "asst_tap": args.slot_asst_tap,
        "asst_hold": args.slot_asst_hold,
        "cap_asst": args.slot_cap_asst,
        "asst_opt": args.slot_asst_opt,
        "cap_menu": args.slot_cap_menu,
    }

    try:
        out_bytes, out_sha = patch_firmware_bytes(
            data,
            stick_dz=args.stick_dz,
            trigger_dz=args.trigger_dz,
            connect_only_adv=connect_only_adv,
            suppress_service_changed=suppress_srv_chg,
            mode2_rumble_pct=args.mode2_rumble,
            ble_poll_ms=args.ble_poll_ms,
            shortcuts=shortcuts,
        )
    except Exception as exc:
        sys.exit(f"Error: {exc}")

    with open(args.output, "wb") as f:
        f.write(out_bytes)

    resolved_slots = {k: _resolve_action(v) for k, v in shortcuts.items()}
    is_default_cfg = (
        args.stick_dz == 6.0
        and args.trigger_dz == 2.5
        and args.mode2_rumble == 55
        and args.ble_poll_ms == 2
        and connect_only_adv
        and resolved_slots == DEFAULT_SHORTCUTS
    )

    print(f"Successfully patched: {args.output} ({len(out_bytes)} bytes)")
    print(f"  Stick inner deadzone    : {args.stick_dz:.1f}% (stock 12.5%)")
    print(f"  Trigger rest deadzone   : {args.trigger_dz:.1f}% (stock 10.0%)")
    print(f"  Mode-2 physical rumble  : {args.mode2_rumble}% (100% LED flash preserved)")
    print(f"  BLE input polling       : {args.ble_poll_ms} ms ({1000 // args.ble_poll_ms} Hz)")
    print(f"  Connect-only ADV fix    : {'ON' if connect_only_adv else 'OFF'}")
    print(f"  Suppress Service Changed: {'ON (Android TV 12)' if suppress_srv_chg else 'OFF (Tesla mode)'}")
    print(f"  Output SHA-256          : {out_sha}")
    if is_default_cfg:
        if suppress_srv_chg:
            assert out_sha == DEFAULT_OUT_SHA256, "Default output hash mismatch!"
            print("  Verified bit-exact match with reference v2.3-xbox-v4.6-mod.bin!")
        else:
            assert out_sha == TESLA_OUT_SHA256, "Tesla output hash mismatch!"
            print("  Verified bit-exact match with reference v4.6 Tesla build!")


if __name__ == "__main__":
    main()
