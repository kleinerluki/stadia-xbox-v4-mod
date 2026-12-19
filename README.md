# Stadia Xbox v4.3 Firmware Mod Patcher

Open-source firmware patcher (C + ARM Thumb-2) built on top of [`wxl0055/stadia-xbox-controller-firmware`](https://github.com/wxl0055/stadia-xbox-controller-firmware) `v2.3-final.bin` for `FR`-unlocked Google Stadia Controllers.

> **No proprietary firmware binaries are included in this repository.** You download the unmodified `v2.3-final.bin` directly from `wxl0055` and patch it locally with `patch_v23.py` (no ARM compiler required).

---

## Why This Mod Exists

Unmodified `v2.3-final.bin` did **not** work out of the box for Cloud Gaming on a **Samsung Smart TV (Tizen 8)**:
- Stock `v2.3-final.bin` advertises itself as `"Xbox-XXXX"` and omits Microsoft's BLE Manufacturer Specific Data (`06 FF 06 00 03 00 80`), so strict BLE hosts like Samsung TVs fail to recognize it properly as an Xbox Wireless Controller.
- Fixing the BLE advertising (`ADV_IND` + `SCAN_RSP` + `0x1812` + DIS `"Microsoft"` / `"1914"` + HOGP flags) got it recognized cleanly with a much more stable connection — and once we had custom ARM Thumb-2 code running inside the controller, we added tighter deadzones, a 4-mode Rumble & Trigger-reactive LED ring, Sniper mode, and Xbox Share!
- **Known limitation (Samsung TV):** While recognition and connection stability are improved, you still need to **re-pair (`Stadia + Y`)** on Samsung Smart TVs after turning the controller off and back on (this mod does *not* fix the underlying Stadia BLE reconnect quirk on Tizen).

Built collaboratively by `kleinerluki` & Antigravity (AI coding assistant).

---

## Features (All Run Directly on the Controller — No Host App Needed!)

### 1. Improved Xbox Series X|S BLE Identity
- Clean 18-byte `ADV_IND`: Flags (`02 01 06`) + Gamepad Appearance (`03 C4`) + `0x1812` HID Service UUID + Microsoft Manufacturer Data (`06 FF 06 00 03 00 80`).
- Clean 26-byte `SCAN_RSP` & GAP Name (`0x2A00`): `"Xbox Wireless Controller"`.
- DIS Manufacturer (`0x2A29`) = `"Microsoft"`, Model Number (`0x2A24`) = `"1914"`.
- GATT HOGP `Write Without Response` enabled on `0x2A4C` and `0x2A4E`.
- **BLE reconnect fix (Android 12 / Android TV):** Suppresses spurious GATT `Service Changed` (`0x0001..0xffff`) indications on reconnect (`gatt_send_srv_chg_ind` at `0x600adb42` and `gatts_chk_pending_ind` at `0x600af04a`), fixing silent/unresponsive HID reconnects after power-cycling the controller without needing to forget and re-pair.
- Preserves `v2.3-final`'s original pleasant main-motor BLE rumble and 1000 Hz USB Xbox + 3.5 mm audio mode.

### 2. Tighter Stick & Trigger Deadzones (KVS Defaults)
| Setting | Stock / `v2.3-final` | `v4.3-mod` Default | Configurable in `patch_v23.py`? |
|---|---:|---:|:---:|
| Inner stick deadzone (`JoyMidDzMilli`) | 12.5% | **6.0%** | Yes (`--stick-dz`) |
| Outer stick deadzone (`JoyEndDzMilli`) | 5.0% | **2.0%** | Fixed |
| Trigger rest deadzone (`TrRestDzMilli`) | 10.0% | **2.5%** | Yes (`--trigger-dz`) |
| Trigger full-pull deadzone (`TrPullDzMilli`) | 5.0% | **2.0%** | Fixed |
| USB without battery (`SupportNoBat`) | Off | **On (`1`)** | Fixed |
| Bug-report combo (`BugReportCombo`) | On | **Off (`0`)** | Fixed |

### 3. Rumble & Trigger-Reactive LED Ring (4 Modes)
The Stadia controller's `TI LP5562` LED driver physically has **Red, Amber/Orange, and White** LEDs wired (no Blue LED / no full RGB). Our 25 Hz driver runs safely via the firmware's mutex-locked I2C driver and works over both **BLE (including Smart TV Cloud Gaming)** and **USB**:

| Mode | Short-Tap Confirmation | Behavior |
|---|---|---|
| **0 — Standard White** *(default on power-on)* | White | Keeps the normal stock white light untouched until you switch modes or hold Sniper mode |
| **1 — Rumble + Trigger Reactive** | Red + Orange | Dim glare-free white idle; smooth **Amber/Orange** glow on LT/RT pull; vivid **Red/Amber** flash with smooth fade on rumble |
| **2 — Dark-Room (Rumble-Only)** | Red | Completely **OFF** while idle; flashes **Red/Amber** only on vibration |
| **3 — Stealth (Always OFF)** | Brief dim Amber | Ring stays completely **OFF** (zero TV glare, max battery life) |

### 4. Both Unused Buttons Repurposed
- **Capture** → **Xbox Share** (over BLE)
- **Google Assistant (Hold)** → **Sniper / Precision Mode** (halves right-stick sensitivity to **50%** while held)
- **Google Assistant (Short Tap < 280 ms)** → **Cycles the 4 LED modes**

---

## Quick Start (Windows, No Compiler Needed)

### Option A — Windows GUI Tool (Recommended, German & English, No PowerShell Needed)
Download **`StadiaModFlasher-Windows-x64.zip`** from the [Releases page](https://github.com/kleinerluki/stadia-xbox-v4-mod/releases), extract it, and run **`StadiaModFlasher.exe`**:
- **Bilingual UI:** Switch seamlessly between **Deutsch (DE)** and **English (EN)** in the top right.
- **Zero-Driver Native HID + WinUSB Support:** Works on fresh Windows 10/11 PCs (native `hidapi`) *and* PCs that already installed WinUSB via Zadig.
- **Live Customizer:** Drag sliders for **Stick** (`6.0%` default) & **Trigger** (`2.5%` default) deadzones, save a patched `.bin` offline, or **Patch & Flash** in one click.
- **License-Clean:** Contains `StadiaModFlasher.exe`, `patch_v23.py`, `HOW_TO_USE.txt`, `README.md`, and `LICENSE` — no Google or `wxl0055` binaries bundled. Just select your own `v2.3-final.bin` and `restricted_ivt_flashloader.bin` (or drop them in the same folder for auto-detection).

### Option B — CLI / PowerShell Method

#### Prerequisites
1. An **`FR`-unlocked** Google Stadia Controller (`FR Blank RT Family` in SDP mode). See [`wxl0055/stadia-fuse-tool`](https://github.com/wxl0055/stadia-fuse-tool) *(note: `FR` unlock is irreversible — proceed at your own risk)*.
2. Download the unmodified **`v2.3-final.bin`** from [`wxl0055/stadia-xbox-controller-firmware`](https://github.com/wxl0055/stadia-xbox-controller-firmware) *(personal, non-commercial use only)*.
3. Download and extract **`StadiaFlashTool.zip`** from [`wxl0055/stadia-xbox-flasher`](https://github.com/wxl0055/stadia-xbox-flasher) *(contains `restricted_ivt_flashloader.bin` and `stadiatool.py`)*.
   - **Note:** `StadiaFlashTool.exe` is in **Chinese** and enforces the unmodified `v2.3-final.bin` SHA-256 hash, so you cannot flash modified binaries through its GUI. Use **`StadiaModFlasher.exe`** above or the `stadiatool.py` CLI via PowerShell below.
4. Python 3 installed on Windows (with `pyusb` if running `stadiatool.py` directly: `pip install pyusb`; `libusb-1.0.dll` is already included in `StadiaFlashTool\_internal\`).

### Step 1 — Patch `v2.3-final.bin` Locally
```powershell
python patch_v23.py path\to\v2.3-final.bin v2.3-xbox-v4.3-mod.bin
```
Optional custom deadzones (no compiler required):
```powershell
python patch_v23.py path\to\v2.3-final.bin v2.3-xbox-v4.3-mod.bin --stick-dz 7.5 --trigger-dz 3.0
```
With default settings (`6.0%` / `2.5%`), `patch_v23.py` verifies the exact output SHA-256:
`d0b3e40296cce67f65191ac552f2472e8be51fe954c7afe05fcc2449b5c75da1`

### Step 2 — Enter SDP Mode
1. **Unplug** the controller and make sure it is **powered off** *(hold the Stadia button for ~4 seconds if needed)*.
2. **Hold `···` (Options)** while plugging the USB-C cable into your PC → **wait for the Windows USB connect sound** *(the LED ring stays off; device enumerates as Google Bootloader `18D1:946B`)*.
3. Release `···`, then **press `···` (Options) + `Assistant` + `A` + `Y` at the same time** → **wait for the Windows disconnect/reconnect sound** *(no LED feedback; device now enumerates as NXP `FR Blank RT Family` `1FC9:0135` = SDP mode)*.

### Step 3 — Flash via PowerShell (`stadiatool.py`)
```powershell
cd "path\to\StadiaFlashTool\_internal\stadiatool"

# 1. Load flashloader (SDP mode expects Report ID intact)
$env:STADIA_HID_STRIP_ID="0"
python stadiatool.py flashloader
```
Wait 2–3 seconds for Windows to enumerate the flashloader device (`15A2:0073`), then:
```powershell
# 2. Flash the patched firmware (Flashloader expects Report ID stripped)
$env:STADIA_HID_STRIP_ID="1"
python stadiatool.py flash_firmware "path\to\v2.3-xbox-v4.3-mod.bin"
```
> **Note on Windows `hid.py` / `STADIA_HID_STRIP_ID`:** On Windows, `stadiatool.py`'s `hid.py` backend uses `libusb` (`WinUSB` driver via Zadig for both `1FC9:0135` and `15A2:0073`). If your `stadiatool` copy doesn't handle the Report-ID byte automatically between SDP and Flashloader, `STADIA_HID_STRIP_ID="0"` (for `flashloader`) and `"1"` (for `flash_firmware`) switches it cleanly. *(If `pyusb` complains it can't find a backend, copy `libusb-1.0.dll` from `StadiaFlashTool\_internal\` into `_internal\stadiatool\`.)*

Once `Done!` prints, the controller automatically reboots. Pair via **`Stadia + Y`** (orange blink).

---

## Building From Source (Linux / WSL)

Requires `clang` (with ARM Thumb-2 target) and `binutils-arm-none-eabi`:
```bash
python3 src/build_v4.py path/to/v2.3-final.bin v2.3-xbox-v4.3-mod.bin
```
All C and Thumb-2 assembly sources are in [`src/`](src/):
- `src/stadia_v4_mod.c` — LED engine, Sniper mode, Assistant tap/hold state machine, BLE/USB input hooks
- `src/stadia_v4_stubs.s` — BLE `ADV_IND` / `SCAN_RSP` / DIS hooks & strings
- `src/link.ld` — Linker script targeting free flash space at `0x60146120`

---

## Credits & Disclaimer
- Base Xbox firmware & Windows tools: [`wxl0055/stadia-xbox-controller-firmware`](https://github.com/wxl0055/stadia-xbox-controller-firmware), [`wxl0055/stadia-fuse-tool`](https://github.com/wxl0055/stadia-fuse-tool), [`wxl0055/stadia-xbox-flasher`](https://github.com/wxl0055/stadia-xbox-flasher)
- Stock firmware archive used for reverse-engineering reference: [`uchks/StadiaFW`](https://github.com/uchks/StadiaFW)
- Our original patcher & C/ASM source code in this repository is MIT-licensed. The underlying `v2.3-final.bin` firmware remains subject to its own non-commercial license and is not redistributed here. Flashing custom firmware is at your own risk.
