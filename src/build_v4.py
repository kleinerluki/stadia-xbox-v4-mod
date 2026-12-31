#!/usr/bin/env python3
"""
Builds v2.3-xbox-v4.6-mod.bin from C + Thumb-2 assembly source on top of v2.3-final.bin.

Requirements: clang, arm-none-eabi-as, arm-none-eabi-ld, arm-none-eabi-objcopy, arm-none-eabi-objdump, arm-none-eabi-nm

Usage:
    python3 src/build_v4.py path/to/v2.3-final.bin [output.bin]
"""

import argparse
import hashlib
import os
import struct
import subprocess
import tempfile

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
VMA_BASE = 0x60040000
PAYLOAD_OFF = 0x106120
PAYLOAD_MAX = 0x0EE0
V4_CFG_REL_OFF = 0x30


def encode_thumb_bl(src_vma: int, dst_vma: int) -> bytes:
    dst_vma &= ~1
    offset = dst_vma - (src_vma + 4)
    assert -(1 << 24) <= offset < (1 << 24) and (offset & 1) == 0, f"BL out of range: {offset:#x}"
    s = (offset >> 24) & 1
    i1 = (offset >> 23) & 1
    i2 = (offset >> 22) & 1
    j1 = (~(i1 ^ s)) & 1
    j2 = (~(i2 ^ s)) & 1
    imm10 = (offset >> 12) & 0x3FF
    imm11 = (offset >> 1) & 0x7FF
    hw1 = 0xF000 | (s << 10) | imm10
    hw2 = 0xD000 | (j1 << 13) | (1 << 12) | (j2 << 11) | imm11
    return struct.pack("<HH", hw1, hw2)


def run(cmd):
    return subprocess.check_output(cmd, text=True)


def main():
    parser = argparse.ArgumentParser(description="Compile C+ASM mod and patch v2.3-final.bin")
    parser.add_argument("input", help="Path to unmodified wxl0055 v2.3-final.bin")
    parser.add_argument("output", nargs="?", default="v2.3-xbox-v4.6-mod.bin", help="Output .bin path")
    parser.add_argument("--keep-service-changed", action="store_true",
                        help="Keep GATT Service Changed indications (required for Tesla; default suppresses for Android TV 12)")
    parser.add_argument("--no-connect-only-adv", action="store_true",
                        help="Disable connect-only ADV/SCAN_RSP fix (reverts to stock blank reconnect advertising)")
    parser.add_argument("--ble-poll-ms", type=int, choices=[1, 2, 4], default=2,
                        help="BLE internal input polling interval in ms (1=1000Hz, 2=500Hz default, 4=250Hz stock)")
    parser.add_argument("--mode2-rumble", type=int, default=55,
                        help="Physical rumble strength %% in LED Mode 2 (default: 55, range: 0..100)")
    args = parser.parse_args()
    assert 0 <= args.mode2_rumble <= 100, "--mode2-rumble must be between 0 and 100"

    c_src = os.path.join(SCRIPT_DIR, "stadia_v4_mod.c")
    s_src = os.path.join(SCRIPT_DIR, "stadia_v4_stubs.s")
    ld_scr = os.path.join(SCRIPT_DIR, "link.ld")

    with tempfile.TemporaryDirectory() as tmp:
        c_obj = os.path.join(tmp, "stadia_v4_mod.o")
        s_obj = os.path.join(tmp, "stadia_v4_stubs.o")
        elf = os.path.join(tmp, "stadia_v4.elf")
        raw_bin = os.path.join(tmp, "stadia_v4.bin")

        run([
            "clang", "--target=thumbv7em-none-eabi", "-mcpu=cortex-m7", "-mthumb",
            "-mfloat-abi=soft", "-Oz", "-Wall", "-Wextra", "-Werror",
            "-ffreestanding", "-fno-builtin", "-fno-stack-protector", "-fno-exceptions",
            "-ffunction-sections", "-fdata-sections", "-c", c_src, "-o", c_obj,
        ])
        run(["arm-none-eabi-as", "-mcpu=cortex-m7", "-mthumb", s_src, "-o", s_obj])
        run([
            "arm-none-eabi-ld", "-T", ld_scr, "--gc-sections",
            "-u", "ble_send_input_v4", "-u", "usb_send_input_v4",
            "-u", "led_set_solid_v4", "-u", "battery_poll_v4",
            "-u", "haptic_set_duty_v4", "-u", "get_random_ble_mac_v4",
            "-u", "v4_cfg",
            "--no-warn-rwx-segments", "--no-warn-execstack", "-o", elf, s_obj, c_obj,
        ])

        nm_out = run(["arm-none-eabi-nm", "-n", elf])
        syms = {}
        for line in nm_out.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[0] == "U":
                raise RuntimeError(f"Undefined symbol: {parts[1]}")
            if len(parts) == 3:
                syms[parts[2]] = int(parts[0], 16)

        run(["arm-none-eabi-objcopy", "-O", "binary", elf, raw_bin])
        with open(raw_bin, "rb") as f:
            payload = bytearray(f.read())
        assert len(payload) <= PAYLOAD_MAX, f"Payload too large: {len(payload)} > {PAYLOAD_MAX}"

        cfg_rel = syms["v4_cfg"] - (VMA_BASE + PAYLOAD_OFF)
        assert cfg_rel == V4_CFG_REL_OFF, f"Unexpected v4_cfg offset: {cfg_rel:#x}"
        assert payload[cfg_rel:cfg_rel + 4] == b"V4CF", "Missing V4CF magic in payload"
        payload[cfg_rel + 4] = args.mode2_rumble

        dis_elf = run(["arm-none-eabi-objdump", "-d", elf])
        for bad in ["vldr", "vstr", "vmov", "vmul", "vadd", "vsub", "vdiv", "vcvt", "vpush", "vpop"]:
            assert bad not in dis_elf, f"Unexpected FPU instruction '{bad}'!"

    with open(args.input, "rb") as f:
        fw = bytearray(f.read())
    assert len(fw) == 0x107008, f"Unexpected v2.3-final.bin size: {len(fw):#x}"
    assert fw[PAYLOAD_OFF:PAYLOAD_OFF + len(payload)] == b"\xff" * len(payload)

    def patch(off: int, expected: bytes, new: bytes, desc: str):
        actual = bytes(fw[off:off + len(expected)])
        assert actual == expected, f"Mismatch at 0x{off:06x} ({desc}): got {actual.hex()}"
        fw[off:off + len(new)] = new

    fw[PAYLOAD_OFF:PAYLOAD_OFF + len(payload)] = payload

    patch(0x00c1d8, struct.pack("<I", 0x601423b1), struct.pack("<I", syms["ble_send_input_v4"] | 1), "BLE input")
    patch(0x00c480, struct.pack("<I", 0x60142281), struct.pack("<I", syms["usb_send_input_v4"] | 1), "USB input")
    patch(0x097c94, bytes.fromhex("01f061f8"), encode_thumb_bl(0x600d7c94, syms["led_set_solid_v4"]), "Off-state Charging LED tint")
    patch(0x01acfa, bytes.fromhex("25f069f9"), encode_thumb_bl(0x6005acfa, syms["battery_poll_v4"]), "Battery poll Charging LED refresh")
    patch(0x025954, bytes.fromhex("71f0d0f9"), encode_thumb_bl(0x60065954, syms["haptic_set_duty_v4"]), "Left haptic Mode-2 scaling")
    patch(0x025966, bytes.fromhex("71f0c7f9"), encode_thumb_bl(0x60065966, syms["haptic_set_duty_v4"]), "Right haptic Mode-2 scaling")
    patch(0x01a758, bytes.fromhex("0bf014fa"), encode_thumb_bl(0x6005a758, syms["get_random_ble_mac_v4"]), "BLE MAC Profile hook 1")
    patch(0x03188a, bytes.fromhex("f4f77bf9"), encode_thumb_bl(0x6007188a, syms["get_random_ble_mac_v4"]), "BLE MAC Profile hook 2")
    patch(0x0294e8, bytes.fromhex("23f04003"), bytes.fromhex("23f00803"), "ADV_IND 0x1812 + Flags")
    patch(0x029468, bytes.fromhex("23f00203"), encode_thumb_bl(0x60069468, syms["scan_rsp_mask_fix"]), "SCAN_RSP mask")
    patch(0x040f10, bytes.fromhex("fff7a6ff"), encode_thumb_bl(0x60080f10, syms["scan_rsp_patch"]), "SCAN_RSP name")
    patch(0x041034, bytes.fromhex("2846"), bytes.fromhex("2de0"), "GAP skip suffix")
    patch(0x0410b0, struct.pack("<I", 0x60126307), struct.pack("<I", syms["xbox_name_str"]), "GAP name ptr")
    patch(0x041144, bytes.fromhex("7760dcf77dfc"),
          bytes.fromhex("00bf") + encode_thumb_bl(0x60081146, syms["adv_ind_patch"]), "ADV_IND MS Mfr Data")
    patch(0x041c28, struct.pack("<I", 0x6012651a), struct.pack("<I", syms["ms_mfg_str"]), "DIS Manufacturer")
    patch(0x041ae4, bytes.fromhex("c4f81431"), encode_thumb_bl(0x60081ae4, syms["dis_model_patch"]), "DIS Model")
    patch(0x0cb22c, b"\x08", b"\x0c", "GATT 0x2A4C")
    patch(0x0cb31c, b"\x0a", b"\x0e", "GATT 0x2A4E")
    patch(0x0c40a8, struct.pack("<I", 12500), struct.pack("<I", 6000), "JoyMidDzMilli 6.0%")
    patch(0x0c40c8, struct.pack("<I", 5000), struct.pack("<I", 2000), "JoyEndDzMilli 2.0%")
    patch(0x0c3fe8, struct.pack("<I", 10000), struct.pack("<I", 2500), "TrRestDzMilli 2.5%")
    patch(0x0c4008, struct.pack("<I", 5000), struct.pack("<I", 2000), "TrPullDzMilli 2.0%")
    patch(0x0c4048, struct.pack("<I", 10000), struct.pack("<I", 4000), "TrRestDzAdjMl 4.0%")
    patch(0x0c40e8, struct.pack("<I", 4), struct.pack("<I", args.ble_poll_ms), f"HidPollMs {args.ble_poll_ms}ms")
    patch(0x0c41a8, struct.pack("<I", 0), struct.pack("<I", 1), "SupportNoBat")
    patch(0x0c3f88, struct.pack("<I", 1), struct.pack("<I", 0), "BugReportCombo")

    # Issue #2 (audioslayer): Populate ADV_IND (Flags=0x04) & SCAN_RSP in connect-only mode
    if not args.no_connect_only_adv:
        patch(0x0412a2, bytes.fromhex("80f0dbf9"),
              encode_thumb_bl(0x600812a2, syms["connect_only_adv_patch"]), "Connect-only ADV/SCAN_RSP")

    # PR #1 (knives69): Suppress spurious GATT Service Changed indications on reconnect
    if not args.keep_service_changed:
        patch(0x06db42, bytes.fromhex("45f09cfd"), bytes.fromhex("00bf00bf"),
              "gatt_send_srv_chg_ind: NOP GATTS_HandleValueIndication")
        patch(0x06f04a, bytes.fromhex("44f018fb"), bytes.fromhex("00bf00bf"),
              "gatts_chk_pending_ind: NOP GATTS_HandleValueIndication")

    with open(args.output, "wb") as f:
        f.write(fw)
    print(f"Built {args.output} ({len(fw)} bytes, payload {len(payload)}/{PAYLOAD_MAX} bytes)")
    print(f"  mode2_rumble_pct        : {args.mode2_rumble}%")
    print(f"  ble_poll_ms             : {args.ble_poll_ms} ms ({1000 // args.ble_poll_ms} Hz)")
    print(f"  connect_only_adv        : {not args.no_connect_only_adv}")
    print(f"  suppress_service_changed: {not args.keep_service_changed}")
    print(f"SHA-256: {hashlib.sha256(fw).hexdigest()}")


if __name__ == "__main__":
    main()
