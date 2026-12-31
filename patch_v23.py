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
DEFAULT_OUT_SHA256 = "977386fe6d35eb4125dd0b81a2fabf513e5f7dbebc93fd4b368f5f1939f1f1af"
TESLA_OUT_SHA256 = "8fe5a735637ee287db35a5492cd1b68388fc4c14437d57489d23ab5700ac7497"
PAYLOAD_OFF = 0x106120
V4_CFG_REL_OFF = 0x30

# Action IDs matching enum in src/stadia_v4_mod.c
ACTION_IDS: dict[str, int] = {
    "none": 0,
    "xbox_share": 1,
    "sniper": 2,
    "cycle_led": 3,
    "battery": 4,
    "bt_profile": 5,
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

# Compiled open-source Thumb-2 payload from src/stadia_v4_mod.c + src/stadia_v4_stubs.s (3392 bytes)
PAYLOAD_B64 = (
    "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"
    "YLmeBWBpAwZg0OkBAgpgcEcAIQAiACMwRiBHAAA="
)

# Fixed binary hooks & BLE/GATT/QoL patches (file_offset, expected_hex, replacement_hex, description)
FIXED_PATCHES = [
    (0x00c1d8, "b1231460",     "35651460",     "BLE SendInput -> ble_send_input_v4"),
    (0x00c480, "81221460",     "556c1460",     "USB SendInput -> usb_send_input_v4"),
    (0x097c94, "01f061f8",     "6ef038fb",     "Off-state Charging LED -> led_set_solid_v4"),
    (0x01acfa, "25f069f9",     "ebf0e1fb",     "Battery poll Charging LED -> battery_poll_v4"),
    (0x025954, "71f0d0f9",     "e0f07cfc",     "Left haptic motor -> haptic_set_duty_v4 (Mode-2 scaling)"),
    (0x025966, "71f0c7f9",     "e0f073fc",     "Right haptic motor -> haptic_set_duty_v4 (Mode-2 scaling)"),
    (0x01a758, "0bf014fa",     "ebf09cfd",     "BLE MAC Profile hook 1 -> get_random_ble_mac_v4"),
    (0x03188a, "f4f77bf9",     "d4f003fd",     "BLE MAC Profile hook 2 -> get_random_ble_mac_v4"),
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
