#!/usr/bin/env python3
"""
Standalone zero-dependency patcher for Stadia Xbox Controller Firmware v2.3-final.bin.
Produces v2.3-xbox-v4.5-mod.bin locally without requiring an ARM compiler.

Usage:
    python patch_v23.py v2.3-final.bin [output.bin] [--stick-dz 6.0] [--trigger-dz 2.5]
                        [--keep-service-changed] [--no-connect-only-adv]

Built from src/stadia_v4_mod.c + src/stadia_v4_stubs.s (100% open-source payload).
No Google or wxl0055 firmware binaries are distributed by this repository.
"""

import argparse
import base64
import hashlib
import struct
import sys

V23_FINAL_SHA256 = "50f9bbc3decbc805a8912b709b20ef839e2ec90b769bdc4c2ec40b1aa01e421e"
DEFAULT_OUT_SHA256 = "0f2dad7289cfa70d3d1c4d4b98130326cf7fff843889e6f3883b9a190dd01c4a"
TESLA_OUT_SHA256 = "0b75869ccf2695b36508e0277c9a526356b6257b5033a429636559509bdc0126"
PAYLOAD_OFF = 0x106120

# Compiled open-source Thumb-2 payload from src/stadia_v4_mod.c + src/stadia_v4_stubs.s (2256 bytes)
PAYLOAD_B64 = (
    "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"
)

# Fixed binary hooks & BLE/GATT/QoL patches (file_offset, expected_hex, replacement_hex, description)
FIXED_PATCHES = [
    (0x00c1d8, "b1231460",     "ab641460",     "BLE SendInput -> ble_send_input_v4"),
    (0x00c480, "81221460",     "87691460",     "USB SendInput -> usb_send_input_v4"),
    (0x097c94, "01f061f8",     "6ef0d4fa",     "Off-state Charging LED -> led_set_solid_v4"),
    (0x01acfa, "25f069f9",     "ebf095fb",     "Battery poll Charging LED -> battery_poll_v4"),
    (0x0294e8, "23f04003",     "23f00803",     "ADV_IND: keep 0x1812 HID UUID + Flags, strip TxPower"),
    (0x029468, "23f00203",     "dcf08bfe",     "SCAN_RSP: strip Flags, TxPower, duplicate Appearance"),
    (0x040f10, "fff7a6ff",     "c5f020f9",     "SCAN_RSP: set name 'Xbox Wireless Controller'"),
    (0x041034, "2846",         "2de0",         "GAP 0x2A00: skip -XXXX suffix"),
    (0x0410b0, "07631260",     "20611460",     "GAP 0x2A00: name -> 'Xbox Wireless Controller'"),
    (0x041144, "7760dcf77dfc", "00bfc5f014f8", "ADV_IND: omit name, add MS Mfr Data 06 FF 06 00 03 00 80"),
    (0x041c28, "1a651260",     "3c611460",     "DIS 0x2A29 Manufacturer -> 'Microsoft'"),
    (0x041ae4, "c4f81431",     "c4f054fb",     "DIS 0x2A24 Model Number -> '1914'"),
    (0x0cb22c, "08",           "0c",           "GATT 0x2A4C HID Control Point -> Write | WriteNoRsp"),
    (0x0cb31c, "0a",           "0e",           "GATT 0x2A4E Protocol Mode -> Read | Write | WriteNoRsp"),
    (0x0c40c8, "88130000",     "d0070000",     "KVS JoyEndDzMilli: 5.0% -> 2.0%"),
    (0x0c4008, "88130000",     "d0070000",     "KVS TrPullDzMilli: 5.0% -> 2.0%"),
    (0x0c41a8, "00000000",     "01000000",     "KVS SupportNoBat: 0 -> 1 (USB works without battery)"),
    (0x0c3f88, "01000000",     "00000000",     "KVS BugReportCombo: 1 -> 0"),
]

# Optional reconnect fixes (both enabled by default; Tesla needs suppress_service_changed=False)
CONNECT_ONLY_ADV_PATCH = (
    0x0412a2, "80f0dbf9", "c4f079ff",
    "Connect-only ADV/SCAN_RSP fix (Issue #2 by audioslayer)"
)

SUPPRESS_SERVICE_CHANGED_PATCHES = [
    (0x06db42, "45f09cfd", "00bf00bf", "gatt_send_srv_chg_ind: NOP GATTS_HandleValueIndication (PR #1)"),
    (0x06f04a, "44f018fb", "00bf00bf", "gatts_chk_pending_ind: NOP GATTS_HandleValueIndication (PR #1)"),
]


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
) -> tuple[bytes, str]:
    """Patch unmodified v2.3-final.bin bytes and return (patched_bytes, sha256_hex)."""
    if not (1.0 <= stick_dz <= 25.0):
        raise ValueError("Stick deadzone must be between 1.0% and 25.0%")
    if not (0.5 <= trigger_dz <= 20.0):
        raise ValueError("Trigger deadzone must be between 0.5% and 20.0%")

    in_sha = hashlib.sha256(data).hexdigest()
    if in_sha != V23_FINAL_SHA256:
        raise ValueError(
            f"Input SHA-256 mismatch!\n"
            f"  Got     : {in_sha}\n"
            f"  Expected: {V23_FINAL_SHA256} (unmodified wxl0055 v2.3-final.bin)"
        )

    payload = base64.b64decode(PAYLOAD_B64)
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

    out_bytes = bytes(fw)
    out_sha = hashlib.sha256(out_bytes).hexdigest()
    return out_bytes, out_sha


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Patch wxl0055 v2.3-final.bin into v2.3-xbox-v4.5-mod.bin (no compiler needed)."
    )
    parser.add_argument("input", help="Path to unmodified v2.3-final.bin")
    parser.add_argument("output", nargs="?", default="v2.3-xbox-v4.5-mod.bin", help="Output .bin path")
    parser.add_argument("--stick-dz", type=float, default=6.0,
                        help="Inner stick deadzone in percent (default: 6.0, stock: 12.5)")
    parser.add_argument("--trigger-dz", type=float, default=2.5,
                        help="Resting trigger deadzone in percent (default: 2.5, stock: 10.0)")
    parser.add_argument("--keep-service-changed", action="store_true",
                        help="Keep GATT Service Changed indications (use for Tesla; default suppresses for Android TV 12)")
    parser.add_argument("--no-connect-only-adv", action="store_true",
                        help="Disable connect-only ADV/SCAN_RSP fix (reverts to stock blank reconnect advertising)")
    args = parser.parse_args()

    with open(args.input, "rb") as f:
        data = f.read()

    connect_only_adv = not args.no_connect_only_adv
    suppress_srv_chg = not args.keep_service_changed

    try:
        out_bytes, out_sha = patch_firmware_bytes(
            data,
            stick_dz=args.stick_dz,
            trigger_dz=args.trigger_dz,
            connect_only_adv=connect_only_adv,
            suppress_service_changed=suppress_srv_chg,
        )
    except Exception as exc:
        sys.exit(f"Error: {exc}")

    with open(args.output, "wb") as f:
        f.write(out_bytes)

    print(f"Successfully patched: {args.output} ({len(out_bytes)} bytes)")
    print(f"  Stick inner deadzone    : {args.stick_dz:.1f}% (stock 12.5%)")
    print(f"  Trigger rest deadzone   : {args.trigger_dz:.1f}% (stock 10.0%)")
    print(f"  Connect-only ADV fix    : {'ON' if connect_only_adv else 'OFF'}")
    print(f"  Suppress Service Changed: {'ON (Android TV 12)' if suppress_srv_chg else 'OFF (Tesla mode)'}")
    print(f"  Output SHA-256          : {out_sha}")
    if args.stick_dz == 6.0 and args.trigger_dz == 2.5 and connect_only_adv:
        if suppress_srv_chg:
            assert out_sha == DEFAULT_OUT_SHA256, "Default output hash mismatch!"
            print("  Verified bit-exact match with reference v2.3-xbox-v4.5-mod.bin!")
        else:
            assert out_sha == TESLA_OUT_SHA256, "Tesla output hash mismatch!"
            print("  Verified bit-exact match with reference v4.5 Tesla build!")


if __name__ == "__main__":
    main()
