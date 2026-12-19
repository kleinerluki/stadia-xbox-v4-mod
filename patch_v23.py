#!/usr/bin/env python3
"""
Standalone zero-dependency patcher for Stadia Xbox Controller Firmware v2.3-final.bin.
Produces v2.3-xbox-v4.3-mod.bin locally without requiring an ARM compiler.

Usage:
    python patch_v23.py v2.3-final.bin [output.bin] [--stick-dz 6.0] [--trigger-dz 2.5]

Built from src/stadia_v4_mod.c + src/stadia_v4_stubs.s (100% open-source payload).
No Google or wxl0055 firmware binaries are distributed by this repository.
"""

import argparse
import base64
import hashlib
import struct
import sys

V23_FINAL_SHA256 = "50f9bbc3decbc805a8912b709b20ef839e2ec90b769bdc4c2ec40b1aa01e421e"
DEFAULT_OUT_SHA256 = "d0b3e40296cce67f65191ac552f2472e8be51fe954c7afe05fcc2449b5c75da1"
PAYLOAD_OFF = 0x106120

# Compiled open-source Thumb-2 payload from src/stadia_v4_mod.c + src/stadia_v4_stubs.s (1156 bytes)
PAYLOAD_B64 = (
    "WGJveCBXaXJlbGVzcyBDb250cm9sbGVyAAAAAE1pY3Jvc29mdAAAADE5MTQAAAAAm2UUYBC1BEYY"
    "I2NgAiOE+CwwBPEJAAxJGCIMS5hHIEYQvQtJC0rA+EsQwPhPIApLGEcj8AIDI/AIAyP0AGNwRwZL"
    "xPgUMXBHIGEUYKHTE2AHBv8GAAMAgEXaBWBIYRRggbOwtQKviLAERghoACIHkgeqA2gIRhFGmEdP"
    "8A0BILMHmgoqIdMBeAMpHdEAIafxFgVCXGpUATEKKfrRKEYA8Bn4RvJQEELysTLG8hQAAanN6QEF"
    "CiADkMbyFAIgRpBHAUYC4A0hA+ANIQiwveiwQAhGcEfwtQOvLekAB4KwgEZD8hlgRPZPVEr2wBXG"
    "8g0AxfI0ZMLyAgWARylooUIB0WloDeAAIQAiqVQBMjgq+9FP9v9xLGCoYGmD/yEpdwFGQRpA8t1S"
    "kUIF06hgACFpdul3hfggEGhg6n+Y+AIQwfNADr7xAA8a0QAqRdAqaYIa0ggiKkDYlfggIOq7Kn5P"
    "8AEMACYBMgLwAwIqdgD1gnIBKpi/YkZqYW527nc24Bq5KGEAIoX4ICCY+AYgb/B/BJj4BzAC8WMG"
    "9rLHLoLqBAaD6gQCKL9kKwPSASOF+CAwAeCdK/nS87IG69MT1rJbsgLr1hKAJlKyhupTA4j4BjCG"
    "6lICiPgHIOpohfgf4IIaKCrA8P6AT/AADAEmSvIwQuhgwvIBAhOIsvgCkDaxbn4muf8rmL+58f8P"
    "fNkbCkXyVlZP6hkkxfJVViFGtOtTDzi/WQiWK6T7BmKYvyFGbH9P8KUKmkKYvxpGBPsK9rn1gH84"
    "vxpGq39P6hYpCiw4v0/wAAmiQgP7CvQov5FGJgoKK4X4HZA4vwAmmUIovw5GvvEAD0/wAAGudwTQ"
    "KmmCGp8qiL8BISp+CrFsaQrga35T6gwDGL8BIwtDbGkIvwAsAPCfgKyxABuw8f8/EdwDKiPS0ABN"
    "8gAhwLLA8twBIfoA+U/0UkEh+gD0/yEh+gD4YOACKk/wAARsYVbQASoZ0AAqT/AACU/wAAhT0QAp"
    "T/D/CBi/UCEMRkzgQCRP8AAJT/AACEbgrmiGG7b1L3+/9H2vZuCY+AgAviOY+AkgkEKIvwJGT/Kc"
    "UA4qz/b/cBL7AwBP8hEDwfL+A0pGoPsDA0/wAACIvxgJsEI4vzBGxLJK9qsmoUWYvyJGwvFgA18q"
    "w+vDA0/qgwObsgb7A/NP6pNYiL9P8AAIRiyYv0YkACkMvwRGT/B4CATgACk0Rhi/MCGIRmh+aLGo"
    "fl/6ifGBQgjR6H7hsoFCBNEof1/6iPGBQhbQSvLEcEj2W1xf+onxwvIAAOKyxvINDAAjX/qI9gCW"
    "4EeF+BqQASDsdoX4HIBodgKwvegAB/C98LUDr034BL2EsELygSwDKQRGxvIUDBzR2rEKKxnTEHgD"
    "KBbRZkYAIKfxGgETXAtUATAKKPrRp/EaBShG//dV/gMhCiMgRipGsEcEsF34BLvwvSBGBLBd+AS7"
    "vejwQGBH0OkBAgpgcEcAAA=="
)

# Fixed binary hooks & BLE/GATT/QoL patches (file_offset, expected_hex, replacement_hex, description)
FIXED_PATCHES = [
    (0x00c1d8, "b1231460",     "b1611460",     "BLE SendInput -> ble_send_input_v4"),
    (0x00c480, "81221460",     "3b651460",     "USB SendInput -> usb_send_input_v4"),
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
    (0x06db42, "45f09cfd",     "00bf00bf",     "BLE reconnect fix: suppress gatt_send_srv_chg_ind (0x0001..0xffff)"),
    (0x06f04a, "44f018fb",     "00bf00bf",     "BLE reconnect fix: suppress queued Service Changed in gatts_chk_pending_ind"),
    (0x0c40c8, "88130000",     "d0070000",     "KVS JoyEndDzMilli: 5.0% -> 2.0%"),
    (0x0c4008, "88130000",     "d0070000",     "KVS TrPullDzMilli: 5.0% -> 2.0%"),
    (0x0c41a8, "00000000",     "01000000",     "KVS SupportNoBat: 0 -> 1 (USB works without battery)"),
    (0x0c3f88, "01000000",     "00000000",     "KVS BugReportCombo: 1 -> 0"),
]


def apply_patch(fw: bytearray, off: int, expected: bytes, new: bytes, desc: str) -> None:
    actual = bytes(fw[off:off + len(expected)])
    if actual != expected:
        raise RuntimeError(
            f"Unexpected bytes at 0x{off:06x} ({desc}): got {actual.hex()}, expected {expected.hex()}"
        )
    fw[off:off + len(new)] = new


def patch_firmware_bytes(data: bytes, stick_dz: float = 6.0, trigger_dz: float = 2.5) -> tuple[bytes, str]:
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
        description="Patch wxl0055 v2.3-final.bin into v2.3-xbox-v4.3-mod.bin (no compiler needed)."
    )
    parser.add_argument("input", help="Path to unmodified v2.3-final.bin")
    parser.add_argument("output", nargs="?", default="v2.3-xbox-v4.3-mod.bin", help="Output .bin path")
    parser.add_argument("--stick-dz", type=float, default=6.0,
                        help="Inner stick deadzone in percent (default: 6.0, stock: 12.5)")
    parser.add_argument("--trigger-dz", type=float, default=2.5,
                        help="Resting trigger deadzone in percent (default: 2.5, stock: 10.0)")
    args = parser.parse_args()

    with open(args.input, "rb") as f:
        data = f.read()

    try:
        out_bytes, out_sha = patch_firmware_bytes(data, stick_dz=args.stick_dz, trigger_dz=args.trigger_dz)
    except Exception as exc:
        sys.exit(f"Error: {exc}")

    with open(args.output, "wb") as f:
        f.write(out_bytes)

    print(f"Successfully patched: {args.output} ({len(out_bytes)} bytes)")
    print(f"  Stick inner deadzone : {args.stick_dz:.1f}% (stock 12.5%)")
    print(f"  Trigger rest deadzone: {args.trigger_dz:.1f}% (stock 10.0%)")
    print(f"  Output SHA-256       : {out_sha}")
    if args.stick_dz == 6.0 and args.trigger_dz == 2.5:
        assert out_sha == DEFAULT_OUT_SHA256, "Default output hash mismatch!"
        print("  Verified bit-exact match with reference v2.3-xbox-v4.3-mod.bin!")


if __name__ == "__main__":
    main()
