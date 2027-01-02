#!/usr/bin/env python3
"""
Stadia Xbox Mod Flasher (v4.6) — Modern Lightweight Bilingual (DE/EN) Windows GUI.

Features:
  - Live USB detection (SDP FR/SP, Flashloader, Google Bootloader, Xbox USB)
  - Dual USB backend: native Windows HID (no Zadig required) + WinUSB/libusb fallback
  - Local patching of user-provided `v2.3-final.bin` with customizable Stick & Trigger deadzones,
    Mode-2 rumble intensity, 500 Hz fast BLE polling, BLE auto-reconnect fixes, and a collapsible
    6-slot Shortcut & Button Combo Customizer (defaults active when untouched)
  - Direct flashing of already-patched `.bin` files
  - 100% license-clean: bundles NO proprietary Google or wxl0055 binaries
"""

from __future__ import annotations

import hashlib
import locale
import os
import sys
import threading
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

# Ensure repo root is importable both from source and from PyInstaller bundle
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
    sys.path.insert(0, str(BUNDLE_DIR))
else:
    APP_DIR = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(APP_DIR))
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import patch_v23  # noqa: E402
import usb_flasher  # noqa: E402

APP_VERSION = "v4.6.1"

URLS = {
    "v23": "https://github.com/wxl0055/stadia-xbox-controller-firmware",
    "fuse": "https://github.com/wxl0055/stadia-fuse-tool",
    "flasher": "https://github.com/wxl0055/stadia-xbox-flasher",
    "repo": "https://github.com/kleinerluki/stadia-xbox-v4-mod",
}

# Ordered shortcut slots: (slot_key, allowed_action_ids, default_action_id)
ALL_ACTIONS = [0, 1, 2, 3, 4, 5, 6, 7]
TAP_ACTIONS = [0, 3, 4, 5, 6, 7]

SHORTCUT_SLOTS: list[tuple[str, list[int], int]] = [
    ("capture", ALL_ACTIONS, patch_v23.DEFAULT_SHORTCUTS["capture"]),
    ("asst_tap", TAP_ACTIONS, patch_v23.DEFAULT_SHORTCUTS["asst_tap"]),
    ("asst_hold", ALL_ACTIONS, patch_v23.DEFAULT_SHORTCUTS["asst_hold"]),
    ("cap_asst", ALL_ACTIONS, patch_v23.DEFAULT_SHORTCUTS["cap_asst"]),
    ("asst_opt", ALL_ACTIONS, patch_v23.DEFAULT_SHORTCUTS["asst_opt"]),
    ("cap_menu", ALL_ACTIONS, patch_v23.DEFAULT_SHORTCUTS["cap_menu"]),
]

ACTION_LABELS: dict[str, dict[int, str]] = {
    "de": {
        0: "Deaktiviert (Keine Funktion)",
        1: "Xbox Share / Screenshot (BLE 0x00B2)",
        2: "Sniper-Modus: 50 % rechter Stick (LED: Warmweiß gehalten)",
        3: "LED-Modus wechseln 0–3 (LED: Weiß / Rot+Orange / Rot / Aus)",
        4: "Akkustand 2,5 s anzeigen (LED: Weiß / Warmweiß / Orange / Rot)",
        5: "Bluetooth-Kopplung / Gerät wechseln (Trennt Host, vibriert & blinkt Orange)",
        6: "Hair-Trigger LT/RT Sofort-100 % An/Aus (LED: 2× Orange=An / 1× Weiß=Aus)",
        7: "Nintendo/Retro A↔B & X↔Y Tausch An/Aus (LED: 2× Rot-Orange=An / 1× Weiß=Aus)",
    },
    "en": {
        0: "Disabled (No Action)",
        1: "Xbox Share / Screenshot (BLE 0x00B2)",
        2: "Sniper Mode: 50% Right Stick (LED: Warm White while held)",
        3: "Cycle LED Mode 0–3 (LED: White / Red+Orange / Red / Off)",
        4: "Show Battery Level 2.5s (LED: White / Warm / Orange / Red)",
        5: "Bluetooth Quick-Pair / Switch Device (Disconnects, vibrates & blinks Orange)",
        6: "Hair-Triggers LT/RT Instant-100% On/Off (LED: 2× Orange=On / 1× White=Off)",
        7: "Nintendo/Retro A↔B & X↔Y Swap On/Off (LED: 2× Red-Orange=On / 1× White=Off)",
    },
}

SLOT_LABELS: dict[str, dict[str, str]] = {
    "de": {
        "capture": "Capture-Taste (Drücken / Halten):",
        "asst_tap": "Assistant-Taste (Kurz tippen):",
        "asst_hold": "Assistant-Taste (Gedrückt halten):",
        "cap_asst": "Capture + Assistant (Kombi):",
        "asst_opt": "Assistant + ··· Options (Kombi):",
        "cap_menu": "Capture + ≡ Menü (Kombi):",
    },
    "en": {
        "capture": "Capture Button (Press / Hold):",
        "asst_tap": "Assistant Button (Short Tap):",
        "asst_hold": "Assistant Button (Hold):",
        "cap_asst": "Capture + Assistant (Combo):",
        "asst_opt": "Assistant + ··· Options (Combo):",
        "cap_menu": "Capture + ≡ Menu (Combo):",
    },
}

STRINGS = {
    "de": {
        "title": f"Stadia Xbox Mod Flasher {APP_VERSION}",
        "subtitle": "Xbox BLE Auto-Reconnect • 500 Hz BLE • Kino-Rumble • Akku-LED • Shortcut-Konfigurator",
        "card_device": "1. Controller-Status (USB Live-Erkennung)",
        "sdp_hint": "SDP-Modus: Ausstecken/Aus → ··· (Options) halten & USB-C einstecken → Sound abwarten → ··· + Assistant + A + Y drücken → Sound abwarten.",
        "link_v23": "v2.3-final.bin laden",
        "link_fuse": "FR Fuse Tool (wxl0055)",
        "link_flasher": "Flashloader (wxl0055)",
        "link_repo": "GitHub Repo",
        "st_none": "Kein Stadia-Controller erkannt — bitte im SDP-Modus per USB-C verbinden",
        "st_sdp_fr": "Bereit im SDP-Modus (FR entsperrt) — bereit zum Flashen!",
        "st_sdp_sp": "SDP-Modus erkannt, aber SP (gesperrt)! Bitte zuerst FR-Unlock durchführen.",
        "st_sdp_unk": "SDP-Modus erkannt (1FC9:0135) — bitte sicherstellen, dass Controller FR-entsperrt ist",
        "st_fl": "Bereit im Flashloader-Modus (15A2:0073) — direkt bereit zum Schreiben!",
        "st_boot": "Google Bootloader (18D1:946B) — jetzt ··· + Assistant + A + Y gleichzeitig drücken!",
        "st_xbox": "Verbunden im normalen Xbox-USB-Modus (045E:02B2) — für Flash bitte SDP-Modus starten",
        "st_stadia": "Verbunden im normalen Stadia-Modus (18D1:9400) — für Flash bitte SDP-Modus starten",
        "card_files": "2. Dateien auswählen (lizenzsauber — keine Fremd-Binaries enthalten)",
        "lbl_fw": "Basis-Firmware (v2.3-final.bin oder fertige .bin):",
        "lbl_fl": "Flashloader (restricted_ivt_flashloader.bin):",
        "btn_browse": "Durchsuchen…",
        "fw_none": "Bitte v2.3-final.bin von wxl0055 auswählen",
        "fw_v23_ok": "✓ Original v2.3-final.bin verifiziert — v4.6.1-Mod wird live angewendet",
        "fw_custom": "ℹ Benutzerdefinierte / bereits gepatchte .bin — wird direkt unverändert geflasht",
        "fw_html": "✗ Das ist eine GitHub-HTML-Webseite! Bitte auf GitHub den 'Download raw file'-Button (~1,03 MB) nutzen.",
        "fw_err": "✗ Datei konnte nicht gelesen werden",
        "fl_none": "Erforderlich im SDP-Modus (aus StadiaFlashTool\\_internal\\stadiatool\\data\\)",
        "fl_ok": "✓ Flashloader gefunden",
        "card_mod": "3. Mod-Einstellungen (aktiv bei v2.3-final.bin)",
        "lbl_stick": "Stick-Deadzone innen (Original: 12,5 %):",
        "lbl_trig": "Trigger-Ruhe-Deadzone (Original: 10,0 %):",
        "lbl_m2_rumble": "Vibration im roten Kino-Modus 2 (LED bleibt 100 %):",
        "chk_conn_adv": "Connect-Only Advertising Fix (Auto-Reconnect für Tesla / Samsung TVs)",
        "chk_srv_chg": "GATT Service Changed unterdrücken (Android TV 12 / Samsung TV — für Tesla abwählen)",
        "chk_fast_ble": "500 Hz Schnelles Bluetooth-Polling (2 ms statt 4 ms / 250 Hz — geringere Latenz)",
        "sc_toggle_closed_def": "▸ Shortcuts & Tastenbelegung anpassen (Optional — Standardfunktionen aktiv)",
        "sc_toggle_closed_cus": "▸ Shortcuts & Tastenbelegung anpassen (Eigene Belegung aktiv ✓)",
        "sc_toggle_open_def": "▾ Shortcuts & Tastenbelegung anpassen (Standardfunktionen aktiv)",
        "sc_toggle_open_cus": "▾ Shortcuts & Tastenbelegung anpassen (Eigene Belegung aktiv ✓)",
        "sc_hint": (
            "Wählst du hier nichts aus, bleiben automatisch die gewohnten Standardfunktionen aktiv "
            "(keine versteckten Zusatzkombis). Jede Aktion zeigt ihre passende LED-Bestätigung direkt in der Auswahl:"
        ),
        "btn_sc_reset": "Standard wiederherstellen",
        "mod_summary": (
            "Standard ohne Anpassung: Capture = Xbox Share  •  Assistant tippen = 4 LED-Modi (Modus 2 mit sanfterem Rumble)  •  "
            "Assistant halten = 50 % Sniper  •  Capture+Assistant = Akku-Farbe (auch bei Aus & Laden)"
        ),
        "btn_save": "Nur gepatchte .bin speichern",
        "btn_flash": "Patchen & Controller flashen",
        "btn_flash_direct": "Ausgewählte .bin direkt flashen",
        "btn_flashing": "Flashe… bitte Kabel nicht trennen",
        "log_ready": "Bereit. Wähle v2.3-final.bin aus, um zu patchen oder direkt zu flashen.",
        "err_no_fw": "Bitte zuerst eine Firmware-Datei (.bin) auswählen.",
        "err_need_v23": "Zum Speichern einer gepatchten .bin bitte die originale v2.3-final.bin auswählen.",
        "err_no_fl": "Im SDP-Modus wird restricted_ivt_flashloader.bin benötigt. Bitte auswählen.",
        "save_ok_title": "Gepatchte Firmware gespeichert",
        "save_ok_msg": "Gespeichert unter:\n{path}\n\nSHA-256:\n{sha}",
        "flash_ok_title": "Flash erfolgreich!",
        "flash_ok_msg": "Firmware wurde erfolgreich geflasht und der Controller startet neu.\n\nKopplung per Bluetooth: Stadia + Y gedrückt halten (oranges Blinken).",
        "flash_err_title": "Flash fehlgeschlagen",
        "confirm_title": "Controller flashen?",
        "confirm_msg": (
            "Die Firmware wird jetzt auf den verbundenen Stadia-Controller geflasht.\n"
            "Bitte USB-Kabel während des Vorgangs NICHT trennen!\n\nFortfahren?"
        ),
    },
    "en": {
        "title": f"Stadia Xbox Mod Flasher {APP_VERSION}",
        "subtitle": "Xbox BLE Auto-Reconnect • 500 Hz BLE • Dark-Room Rumble • Battery LED • Shortcut Customizer",
        "card_device": "1. Controller Status (Live USB Detection)",
        "sdp_hint": "SDP Mode: Unplug/Power off → hold ··· (Options) while plugging USB-C → wait for sound → press ··· + Assistant + A + Y → wait for sound.",
        "link_v23": "Get v2.3-final.bin",
        "link_fuse": "FR Fuse Tool (wxl0055)",
        "link_flasher": "Flashloader (wxl0055)",
        "link_repo": "GitHub Repo",
        "st_none": "No Stadia controller detected — please connect in SDP mode via USB-C",
        "st_sdp_fr": "Ready in SDP Mode (FR Unlocked) — ready to flash!",
        "st_sdp_sp": "SDP Mode detected, but SP (locked)! Run FR unlock first.",
        "st_sdp_unk": "SDP Mode detected (1FC9:0135) — ensure controller is FR unlocked",
        "st_fl": "Ready in Flashloader Mode (15A2:0073) — ready to write firmware!",
        "st_boot": "Google Bootloader (18D1:946B) — now press ··· + Assistant + A + Y simultaneously!",
        "st_xbox": "Connected in normal Xbox USB mode (045E:02B2) — enter SDP mode to flash",
        "st_stadia": "Connected in normal Stadia mode (18D1:9400) — enter SDP mode to flash",
        "card_files": "2. Select Files (License-Clean — No Proprietary Binaries Bundled)",
        "lbl_fw": "Base Firmware (v2.3-final.bin or custom .bin):",
        "lbl_fl": "Flashloader (restricted_ivt_flashloader.bin):",
        "btn_browse": "Browse…",
        "fw_none": "Please select v2.3-final.bin from wxl0055",
        "fw_v23_ok": "✓ Original v2.3-final.bin verified — v4.6 mod will be applied live",
        "fw_custom": "ℹ Custom / already patched .bin — will be flashed directly as-is",
        "fw_html": "✗ This is a GitHub HTML webpage! Use the 'Download raw file' button on GitHub (~1.03 MB).",
        "fw_err": "✗ Could not read file",
        "fl_none": "Required in SDP mode (found in StadiaFlashTool\\_internal\\stadiatool\\data\\)",
        "fl_ok": "✓ Flashloader ready",
        "card_mod": "3. Mod Settings (Active for v2.3-final.bin)",
        "lbl_stick": "Inner Stick Deadzone (Stock: 12.5%):",
        "lbl_trig": "Trigger Rest Deadzone (Stock: 10.0%):",
        "lbl_m2_rumble": "Mode-2 Dark-Room Rumble Strength (LED stays 100%):",
        "chk_conn_adv": "Connect-Only Advertising Fix (Auto-reconnect for Tesla / Samsung TVs)",
        "chk_srv_chg": "Suppress GATT Service Changed (Android TV 12 / Samsung TV — uncheck for Tesla)",
        "chk_fast_ble": "500 Hz Fast Bluetooth Input Polling (2 ms vs 4 ms / 250 Hz stock — lower latency)",
        "sc_toggle_closed_def": "▸ Customize Shortcuts & Button Combos (Optional — Defaults active)",
        "sc_toggle_closed_cus": "▸ Customize Shortcuts & Button Combos (Custom mapping active ✓)",
        "sc_toggle_open_def": "▾ Customize Shortcuts & Button Combos (Defaults active)",
        "sc_toggle_open_cus": "▾ Customize Shortcuts & Button Combos (Custom mapping active ✓)",
        "sc_hint": (
            "If left untouched, only the familiar default shortcuts remain active "
            "(no extra combos enabled). Each option lists its action and LED ring feedback:"
        ),
        "btn_sc_reset": "Reset Defaults",
        "mod_summary": (
            "Untouched defaults: Capture = Xbox Share  •  Tap Assistant = 4 LED Modes (Mode 2 with gentler rumble)  •  "
            "Hold Assistant = 50% Sniper  •  Capture+Assistant = Battery Color (also while Off & Charging)"
        ),
        "btn_save": "Save Patched .bin Only",
        "btn_flash": "Patch & Flash Controller",
        "btn_flash_direct": "Flash Selected .bin Directly",
        "btn_flashing": "Flashing… do NOT unplug USB",
        "log_ready": "Ready. Select v2.3-final.bin to patch or flash directly.",
        "err_no_fw": "Please select a firmware file (.bin) first.",
        "err_need_v23": "To save a patched .bin, please select the unmodified v2.3-final.bin.",
        "err_no_fl": "restricted_ivt_flashloader.bin is required in SDP mode. Please select it.",
        "save_ok_title": "Patched Firmware Saved",
        "save_ok_msg": "Saved to:\n{path}\n\nSHA-256:\n{sha}",
        "flash_ok_title": "Flash Successful!",
        "flash_ok_msg": "Firmware flashed successfully and the controller is rebooting.\n\nPair via Bluetooth: hold Stadia + Y (orange blink).",
        "flash_err_title": "Flash Failed",
        "confirm_title": "Flash Controller?",
        "confirm_msg": (
            "This will flash the firmware to the connected Stadia Controller.\n"
            "Do NOT disconnect the USB cable while flashing!\n\nContinue?"
        ),
    },
}


def _detect_default_lang() -> str:
    try:
        lang = (locale.getlocale()[0] or os.environ.get("LANG", "")).lower()
        if lang.startswith("de"):
            return "de"
    except Exception:
        pass
    return "en"


class StadiaModFlasherApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.lang = _detect_default_lang()
        self.fw_path = ""
        self.fw_mode = "none"  # "none", "v23", "custom", "html", "error"
        self.fl_path = ""
        self.dev_status = usb_flasher.DeviceStatus("none")
        self.is_flashing = False
        self.shortcuts_expanded = False
        self.slot_values: dict[str, int] = dict(patch_v23.DEFAULT_SHORTCUTS)
        self.slot_lbl_widgets: dict[str, ctk.CTkLabel] = {}
        self.slot_opt_widgets: dict[str, ctk.CTkOptionMenu] = {}

        self.geometry("800x880")
        self.minsize(730, 760)

        self._build_ui()
        self._auto_find_files()
        self._apply_language()
        self._poll_device()

    def t(self, key: str) -> str:
        return STRINGS[self.lang][key]

    # ------------------------------------------------------------------
    # UI Construction (ALL CTkFont sizes strictly integers for Windows Tk)
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        # Header (pinned top)
        hdr = ctk.CTkFrame(self, fg_color="transparent")
        hdr.grid(row=0, column=0, padx=20, pady=(14, 6), sticky="ew")
        hdr.grid_columnconfigure(0, weight=1)

        title_box = ctk.CTkFrame(hdr, fg_color="transparent")
        title_box.grid(row=0, column=0, sticky="w")
        self.lbl_title = ctk.CTkLabel(title_box, text="", font=ctk.CTkFont(size=22, weight="bold"))
        self.lbl_title.pack(anchor="w")
        self.lbl_subtitle = ctk.CTkLabel(title_box, text="", text_color="#9CA3AF", font=ctk.CTkFont(size=12))
        self.lbl_subtitle.pack(anchor="w")

        self.lang_switch = ctk.CTkSegmentedButton(
            hdr,
            values=["DE", "EN"],
            width=96,
            command=self._on_lang_change,
        )
        self.lang_switch.set(self.lang.upper())
        self.lang_switch.grid(row=0, column=1, sticky="e")

        # Main scrollable body (Cards 1, 2, 3 + expandable Shortcut Customizer)
        body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, padx=12, pady=2, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)

        # Card 1: Live Controller Status
        c_dev = ctk.CTkFrame(body, corner_radius=12)
        c_dev.grid(row=0, column=0, padx=8, pady=5, sticky="ew")
        c_dev.grid_columnconfigure(0, weight=1)

        self.lbl_card_dev = ctk.CTkLabel(c_dev, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self.lbl_card_dev.grid(row=0, column=0, padx=16, pady=(10, 4), sticky="w")

        self.status_badge = ctk.CTkLabel(
            c_dev,
            text="",
            corner_radius=8,
            fg_color="#374151",
            text_color="#F3F4F6",
            padx=12,
            pady=7,
            anchor="w",
            font=ctk.CTkFont(size=13, weight="bold"),
        )
        self.status_badge.grid(row=1, column=0, padx=16, pady=(0, 5), sticky="ew")

        self.lbl_sdp_hint = ctk.CTkLabel(
            c_dev,
            text="",
            text_color="#9CA3AF",
            font=ctk.CTkFont(size=11),
            justify="left",
            wraplength=700,
        )
        self.lbl_sdp_hint.grid(row=2, column=0, padx=16, pady=(0, 6), sticky="w")

        links_row = ctk.CTkFrame(c_dev, fg_color="transparent")
        links_row.grid(row=3, column=0, padx=16, pady=(0, 10), sticky="w")
        self.btn_link_v23 = ctk.CTkButton(links_row, text="", height=26, fg_color="#1F2937", hover_color="#374151",
                                          font=ctk.CTkFont(size=11), command=lambda: webbrowser.open(URLS["v23"]))
        self.btn_link_v23.pack(side="left", padx=(0, 8))
        self.btn_link_fuse = ctk.CTkButton(links_row, text="", height=26, fg_color="#1F2937", hover_color="#374151",
                                           font=ctk.CTkFont(size=11), command=lambda: webbrowser.open(URLS["fuse"]))
        self.btn_link_fuse.pack(side="left", padx=(0, 8))
        self.btn_link_fl = ctk.CTkButton(links_row, text="", height=26, fg_color="#1F2937", hover_color="#374151",
                                         font=ctk.CTkFont(size=11), command=lambda: webbrowser.open(URLS["flasher"]))
        self.btn_link_fl.pack(side="left", padx=(0, 8))
        self.btn_link_repo = ctk.CTkButton(links_row, text="", height=26, fg_color="#1F2937", hover_color="#374151",
                                           font=ctk.CTkFont(size=11), command=lambda: webbrowser.open(URLS["repo"]))
        self.btn_link_repo.pack(side="left")

        # Card 2: File Selection
        c_files = ctk.CTkFrame(body, corner_radius=12)
        c_files.grid(row=1, column=0, padx=8, pady=5, sticky="ew")
        c_files.grid_columnconfigure(0, weight=1)

        self.lbl_card_files = ctk.CTkLabel(c_files, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self.lbl_card_files.grid(row=0, column=0, columnspan=2, padx=16, pady=(10, 4), sticky="w")

        self.lbl_fw = ctk.CTkLabel(c_files, text="", font=ctk.CTkFont(size=12))
        self.lbl_fw.grid(row=1, column=0, columnspan=2, padx=16, pady=(2, 2), sticky="w")

        self.ent_fw = ctk.CTkEntry(c_files, placeholder_text="v2.3-final.bin")
        self.ent_fw.grid(row=2, column=0, padx=(16, 8), pady=(0, 2), sticky="ew")
        self.btn_fw = ctk.CTkButton(c_files, text="", width=115, command=self._browse_fw)
        self.btn_fw.grid(row=2, column=1, padx=(0, 16), pady=(0, 2))

        self.lbl_fw_status = ctk.CTkLabel(c_files, text="", font=ctk.CTkFont(size=11), text_color="#9CA3AF")
        self.lbl_fw_status.grid(row=3, column=0, columnspan=2, padx=16, pady=(0, 6), sticky="w")

        self.lbl_fl = ctk.CTkLabel(c_files, text="", font=ctk.CTkFont(size=12))
        self.lbl_fl.grid(row=4, column=0, columnspan=2, padx=16, pady=(2, 2), sticky="w")

        self.ent_fl = ctk.CTkEntry(c_files, placeholder_text="restricted_ivt_flashloader.bin")
        self.ent_fl.grid(row=5, column=0, padx=(16, 8), pady=(0, 2), sticky="ew")
        self.btn_fl = ctk.CTkButton(c_files, text="", width=115, command=self._browse_fl)
        self.btn_fl.grid(row=5, column=1, padx=(0, 16), pady=(0, 2))

        self.lbl_fl_status = ctk.CTkLabel(c_files, text="", font=ctk.CTkFont(size=11), text_color="#9CA3AF")
        self.lbl_fl_status.grid(row=6, column=0, columnspan=2, padx=16, pady=(0, 10), sticky="w")

        # Card 3: Mod Settings + Collapsible Shortcut Customizer
        c_mod = ctk.CTkFrame(body, corner_radius=12)
        c_mod.grid(row=2, column=0, padx=8, pady=5, sticky="ew")
        c_mod.grid_columnconfigure(1, weight=1)

        self.lbl_card_mod = ctk.CTkLabel(c_mod, text="", font=ctk.CTkFont(size=14, weight="bold"))
        self.lbl_card_mod.grid(row=0, column=0, columnspan=3, padx=16, pady=(10, 4), sticky="w")

        self.lbl_stick = ctk.CTkLabel(c_mod, text="", font=ctk.CTkFont(size=12))
        self.lbl_stick.grid(row=1, column=0, padx=(16, 10), pady=3, sticky="w")
        self.sld_stick = ctk.CTkSlider(c_mod, from_=2.0, to=12.5, number_of_steps=21, command=self._on_stick_slide)
        self.sld_stick.set(6.0)
        self.sld_stick.grid(row=1, column=1, padx=8, pady=3, sticky="ew")
        self.val_stick = ctk.CTkLabel(c_mod, text="6.0 %", width=58, font=ctk.CTkFont(size=12, weight="bold"))
        self.val_stick.grid(row=1, column=2, padx=(0, 16), pady=3, sticky="e")

        self.lbl_trig = ctk.CTkLabel(c_mod, text="", font=ctk.CTkFont(size=12))
        self.lbl_trig.grid(row=2, column=0, padx=(16, 10), pady=3, sticky="w")
        self.sld_trig = ctk.CTkSlider(c_mod, from_=1.0, to=10.0, number_of_steps=18, command=self._on_trig_slide)
        self.sld_trig.set(2.5)
        self.sld_trig.grid(row=2, column=1, padx=8, pady=3, sticky="ew")
        self.val_trig = ctk.CTkLabel(c_mod, text="2.5 %", width=58, font=ctk.CTkFont(size=12, weight="bold"))
        self.val_trig.grid(row=2, column=2, padx=(0, 16), pady=3, sticky="e")

        self.lbl_m2_rumble = ctk.CTkLabel(c_mod, text="", font=ctk.CTkFont(size=12))
        self.lbl_m2_rumble.grid(row=3, column=0, padx=(16, 10), pady=3, sticky="w")
        self.sld_m2_rumble = ctk.CTkSlider(c_mod, from_=0, to=100, number_of_steps=20, command=self._on_m2_rumble_slide)
        self.sld_m2_rumble.set(55)
        self.sld_m2_rumble.grid(row=3, column=1, padx=8, pady=3, sticky="ew")
        self.val_m2_rumble = ctk.CTkLabel(c_mod, text="55 %", width=58, font=ctk.CTkFont(size=12, weight="bold"))
        self.val_m2_rumble.grid(row=3, column=2, padx=(0, 16), pady=3, sticky="e")

        self.chk_conn_adv = ctk.CTkCheckBox(c_mod, text="", font=ctk.CTkFont(size=12))
        self.chk_conn_adv.select()
        self.chk_conn_adv.grid(row=4, column=0, columnspan=3, padx=16, pady=(6, 2), sticky="w")

        self.chk_srv_chg = ctk.CTkCheckBox(c_mod, text="", font=ctk.CTkFont(size=12))
        self.chk_srv_chg.select()
        self.chk_srv_chg.grid(row=5, column=0, columnspan=3, padx=16, pady=2, sticky="w")

        self.chk_fast_ble = ctk.CTkCheckBox(c_mod, text="", font=ctk.CTkFont(size=12))
        self.chk_fast_ble.select()
        self.chk_fast_ble.grid(row=6, column=0, columnspan=3, padx=16, pady=(2, 6), sticky="w")

        # Collapsible Shortcut Customizer Header Button
        self.btn_sc_toggle = ctk.CTkButton(
            c_mod,
            text="",
            height=32,
            anchor="w",
            fg_color="#1F2937",
            hover_color="#374151",
            text_color="#E5E7EB",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._toggle_shortcuts_panel,
        )
        self.btn_sc_toggle.grid(row=7, column=0, columnspan=3, padx=16, pady=(2, 4), sticky="ew")

        # Expandable Panel (hidden by default so UI stays uncluttered!)
        self.frm_shortcuts = ctk.CTkFrame(c_mod, corner_radius=8, fg_color="#111827")
        self.frm_shortcuts.grid_columnconfigure(1, weight=1)

        sc_top = ctk.CTkFrame(self.frm_shortcuts, fg_color="transparent")
        sc_top.grid(row=0, column=0, columnspan=2, padx=12, pady=(10, 6), sticky="ew")
        sc_top.grid_columnconfigure(0, weight=1)

        self.lbl_sc_hint = ctk.CTkLabel(
            sc_top,
            text="",
            text_color="#9CA3AF",
            font=ctk.CTkFont(size=11),
            justify="left",
            wraplength=520,
        )
        self.lbl_sc_hint.grid(row=0, column=0, padx=(0, 8), sticky="w")

        self.btn_sc_reset = ctk.CTkButton(
            sc_top,
            text="",
            width=150,
            height=26,
            fg_color="#374151",
            hover_color="#4B5563",
            font=ctk.CTkFont(size=11),
            command=self._reset_shortcuts,
        )
        self.btn_sc_reset.grid(row=0, column=1, sticky="e")

        for idx, (slot_key, _allowed, _def_id) in enumerate(SHORTCUT_SLOTS, start=1):
            lbl = ctk.CTkLabel(self.frm_shortcuts, text="", font=ctk.CTkFont(size=12))
            lbl.grid(row=idx, column=0, padx=(12, 10), pady=4, sticky="w")
            opt = ctk.CTkOptionMenu(
                self.frm_shortcuts,
                values=[""],
                font=ctk.CTkFont(size=11),
                dropdown_font=ctk.CTkFont(size=11),
                fg_color="#1F2937",
                button_color="#2563EB",
                button_hover_color="#1D4ED8",
                command=lambda choice, sk=slot_key: self._on_slot_select(sk, choice),
            )
            opt.grid(row=idx, column=1, padx=(0, 12), pady=4, sticky="ew")
            self.slot_lbl_widgets[slot_key] = lbl
            self.slot_opt_widgets[slot_key] = opt

        # Small bottom spacer inside frm_shortcuts
        ctk.CTkFrame(self.frm_shortcuts, height=6, fg_color="transparent").grid(
            row=len(SHORTCUT_SLOTS) + 1, column=0, columnspan=2
        )

        self.lbl_mod_summary = ctk.CTkLabel(
            c_mod,
            text="",
            text_color="#93C5FD",
            font=ctk.CTkFont(size=11),
            justify="left",
            wraplength=700,
        )
        self.lbl_mod_summary.grid(row=9, column=0, columnspan=3, padx=16, pady=(4, 10), sticky="w")

        # Card 4: Actions + Progress + Log (pinned bottom)
        c_act = ctk.CTkFrame(self, corner_radius=12)
        c_act.grid(row=2, column=0, padx=20, pady=(4, 14), sticky="ew")
        c_act.grid_columnconfigure(0, weight=1)
        c_act.grid_columnconfigure(1, weight=1)

        self.btn_save = ctk.CTkButton(
            c_act,
            text="",
            height=38,
            fg_color="#374151",
            hover_color="#4B5563",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._on_save_only,
        )
        self.btn_save.grid(row=0, column=0, padx=(16, 8), pady=(12, 8), sticky="ew")

        self.btn_flash = ctk.CTkButton(
            c_act,
            text="",
            height=38,
            fg_color="#2563EB",
            hover_color="#1D4ED8",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._on_flash_click,
        )
        self.btn_flash.grid(row=0, column=1, padx=(8, 16), pady=(12, 8), sticky="ew")

        self.progress = ctk.CTkProgressBar(c_act, height=10)
        self.progress.set(0.0)
        self.progress.grid(row=1, column=0, columnspan=2, padx=16, pady=(0, 8), sticky="ew")

        self.log_box = ctk.CTkTextbox(
            c_act,
            font=ctk.CTkFont(family="Consolas" if sys.platform == "win32" else "monospace", size=11),
            state="disabled",
            height=105,
        )
        self.log_box.grid(row=2, column=0, columnspan=2, padx=16, pady=(0, 12), sticky="ew")

    # ------------------------------------------------------------------
    # Collapsible Shortcut Customizer Helpers
    # ------------------------------------------------------------------

    def _is_custom_shortcuts(self) -> bool:
        return self.slot_values != patch_v23.DEFAULT_SHORTCUTS

    def _update_shortcut_toggle_label(self) -> None:
        cus = self._is_custom_shortcuts()
        if self.shortcuts_expanded:
            key = "sc_toggle_open_cus" if cus else "sc_toggle_open_def"
        else:
            key = "sc_toggle_closed_cus" if cus else "sc_toggle_closed_def"
        self.btn_sc_toggle.configure(
            text=self.t(key),
            text_color="#34D399" if cus else "#E5E7EB",
        )

    def _toggle_shortcuts_panel(self) -> None:
        self.shortcuts_expanded = not self.shortcuts_expanded
        if self.shortcuts_expanded:
            self.frm_shortcuts.grid(row=8, column=0, columnspan=3, padx=16, pady=(2, 6), sticky="ew")
        else:
            self.frm_shortcuts.grid_forget()
        self._update_shortcut_toggle_label()

    def _refresh_shortcut_dropdowns(self) -> None:
        act_map = ACTION_LABELS[self.lang]
        slot_map = SLOT_LABELS[self.lang]
        for slot_key, allowed_ids, _def_id in SHORTCUT_SLOTS:
            self.slot_lbl_widgets[slot_key].configure(text=slot_map[slot_key])
            choices = [act_map[aid] for aid in allowed_ids]
            opt = self.slot_opt_widgets[slot_key]
            opt.configure(values=choices)
            cur_id = self.slot_values[slot_key]
            if cur_id not in allowed_ids:
                cur_id = allowed_ids[0]
                self.slot_values[slot_key] = cur_id
            opt.set(act_map[cur_id])
        self._update_shortcut_toggle_label()

    def _on_slot_select(self, slot_key: str, selected_label: str) -> None:
        act_map = ACTION_LABELS[self.lang]
        for aid, label in act_map.items():
            if label == selected_label:
                self.slot_values[slot_key] = aid
                break
        self._update_shortcut_toggle_label()

    def _reset_shortcuts(self) -> None:
        self.slot_values = dict(patch_v23.DEFAULT_SHORTCUTS)
        self._refresh_shortcut_dropdowns()

    # ------------------------------------------------------------------
    # Language & UI Updates
    # ------------------------------------------------------------------

    def _on_lang_change(self, value: str) -> None:
        self.lang = value.lower()
        self._apply_language()

    def _apply_language(self) -> None:
        self.title(self.t("title"))
        self.lbl_title.configure(text=self.t("title"))
        self.lbl_subtitle.configure(text=self.t("subtitle"))
        self.lbl_card_dev.configure(text=self.t("card_device"))
        self.lbl_sdp_hint.configure(text=self.t("sdp_hint"))
        self.btn_link_v23.configure(text=self.t("link_v23"))
        self.btn_link_fuse.configure(text=self.t("link_fuse"))
        self.btn_link_fl.configure(text=self.t("link_flasher"))
        self.btn_link_repo.configure(text=self.t("link_repo"))
        self.lbl_card_files.configure(text=self.t("card_files"))
        self.lbl_fw.configure(text=self.t("lbl_fw"))
        self.lbl_fl.configure(text=self.t("lbl_fl"))
        self.btn_fw.configure(text=self.t("btn_browse"))
        self.btn_fl.configure(text=self.t("btn_browse"))
        self.lbl_card_mod.configure(text=self.t("card_mod"))
        self.lbl_stick.configure(text=self.t("lbl_stick"))
        self.lbl_trig.configure(text=self.t("lbl_trig"))
        self.lbl_m2_rumble.configure(text=self.t("lbl_m2_rumble"))
        self.chk_conn_adv.configure(text=self.t("chk_conn_adv"))
        self.chk_srv_chg.configure(text=self.t("chk_srv_chg"))
        self.chk_fast_ble.configure(text=self.t("chk_fast_ble"))
        self.lbl_sc_hint.configure(text=self.t("sc_hint"))
        self.btn_sc_reset.configure(text=self.t("btn_sc_reset"))
        self.lbl_mod_summary.configure(text=self.t("mod_summary"))
        self.btn_save.configure(text=self.t("btn_save"))

        self._refresh_shortcut_dropdowns()
        self._refresh_file_labels()
        self._render_device_status()
        if not self.is_flashing:
            self.btn_flash.configure(
                text=self.t("btn_flash_direct") if self.fw_mode == "custom" else self.t("btn_flash")
            )
        if not self.log_box.get("1.0", "end").strip():
            self._log(self.t("log_ready"))

    def _on_stick_slide(self, val: float) -> None:
        v = round(val * 2) / 2
        self.val_stick.configure(text=f"{v:.1f} %")

    def _on_trig_slide(self, val: float) -> None:
        v = round(val * 2) / 2
        self.val_trig.configure(text=f"{v:.1f} %")

    def _on_m2_rumble_slide(self, val: float) -> None:
        v = int(round(val / 5.0) * 5)
        self.val_m2_rumble.configure(text=f"{v} %")

    def _log(self, msg: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    # ------------------------------------------------------------------
    # File Discovery & Selection
    # ------------------------------------------------------------------

    def _auto_find_files(self) -> None:
        candidates_fl = [
            APP_DIR / "restricted_ivt_flashloader.bin",
            APP_DIR / "data" / "restricted_ivt_flashloader.bin",
            APP_DIR / "_internal" / "stadiatool" / "data" / "restricted_ivt_flashloader.bin",
            Path.home() / "Downloads" / "StadiaFlashTool" / "_internal" / "stadiatool" / "data" / "restricted_ivt_flashloader.bin",
        ]
        for p in candidates_fl:
            if p.is_file():
                self._set_fl_path(str(p))
                break

        candidates_fw = [
            APP_DIR / "v2.3-final.bin",
            Path.home() / "Downloads" / "v2.3-final.bin",
        ]
        for p in candidates_fw:
            if p.is_file():
                self._set_fw_path(str(p))
                break

    def _browse_fw(self) -> None:
        path = filedialog.askopenfilename(
            title=self.t("lbl_fw"),
            filetypes=[("Firmware Binary", "*.bin"), ("All Files", "*.*")],
        )
        if path:
            self._set_fw_path(path)

    def _browse_fl(self) -> None:
        path = filedialog.askopenfilename(
            title=self.t("lbl_fl"),
            filetypes=[("Flashloader Binary", "*.bin"), ("All Files", "*.*")],
        )
        if path:
            self._set_fl_path(path)

    def _set_fw_path(self, path: str) -> None:
        self.fw_path = path
        self.ent_fw.delete(0, "end")
        self.ent_fw.insert(0, path)
        try:
            data = Path(path).read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            head = data[:64].lstrip().lower()
            if sha == patch_v23.V23_FINAL_SHA256:
                self.fw_mode = "v23"
            elif head.startswith((b"<!doctype", b"<html")):
                self.fw_mode = "html"
            else:
                self.fw_mode = "custom"
        except Exception:
            self.fw_mode = "error"
        self._refresh_file_labels()

    def _set_fl_path(self, path: str) -> None:
        self.fl_path = path
        self.ent_fl.delete(0, "end")
        self.ent_fl.insert(0, path)
        self._refresh_file_labels()

    def _set_mod_controls_state(self, state: str) -> None:
        self.sld_stick.configure(state=state)
        self.sld_trig.configure(state=state)
        self.sld_m2_rumble.configure(state=state)
        self.chk_conn_adv.configure(state=state)
        self.chk_srv_chg.configure(state=state)
        self.chk_fast_ble.configure(state=state)
        self.btn_sc_toggle.configure(state=state)
        self.btn_sc_reset.configure(state=state)
        for opt in self.slot_opt_widgets.values():
            opt.configure(state=state)

    def _refresh_file_labels(self) -> None:
        if self.fw_mode == "v23":
            self.lbl_fw_status.configure(text=self.t("fw_v23_ok"), text_color="#34D399")
            self._set_mod_controls_state("normal")
            if not self.is_flashing:
                self.btn_flash.configure(text=self.t("btn_flash"))
        elif self.fw_mode == "custom":
            self.lbl_fw_status.configure(text=self.t("fw_custom"), text_color="#60A5FA")
            self._set_mod_controls_state("disabled")
            if not self.is_flashing:
                self.btn_flash.configure(text=self.t("btn_flash_direct"))
        elif self.fw_mode == "html":
            self.lbl_fw_status.configure(text=self.t("fw_html"), text_color="#F87171")
            self._set_mod_controls_state("disabled")
        elif self.fw_mode == "error":
            self.lbl_fw_status.configure(text=self.t("fw_err"), text_color="#F87171")
            self._set_mod_controls_state("disabled")
        else:
            self.lbl_fw_status.configure(text=self.t("fw_none"), text_color="#9CA3AF")

        if self.fl_path and Path(self.fl_path).is_file():
            self.lbl_fl_status.configure(text=f"{self.t('fl_ok')} ({Path(self.fl_path).name})", text_color="#34D399")
        else:
            self.lbl_fl_status.configure(text=self.t("fl_none"), text_color="#9CA3AF")

    # ------------------------------------------------------------------
    # Live USB Polling
    # ------------------------------------------------------------------

    def _poll_device(self) -> None:
        if not self.is_flashing:
            try:
                self.dev_status = usb_flasher.detect_device()
            except Exception:
                self.dev_status = usb_flasher.DeviceStatus("none")
            self._render_device_status()
        self.after(1200, self._poll_device)

    def _render_device_status(self) -> None:
        st = self.dev_status.state
        mapping = {
            "sdp_fr": ("st_sdp_fr", "#065F46", "#D1FAE5"),
            "sdp_sp": ("st_sdp_sp", "#92400E", "#FEF3C7"),
            "sdp_unknown": ("st_sdp_unk", "#1E40AF", "#DBEAFE"),
            "flashloader": ("st_fl", "#1E40AF", "#DBEAFE"),
            "bootloader": ("st_boot", "#92400E", "#FEF3C7"),
            "xbox_usb": ("st_xbox", "#374151", "#E5E7EB"),
            "stadia_usb": ("st_stadia", "#374151", "#E5E7EB"),
            "none": ("st_none", "#374151", "#D1D5DB"),
        }
        key, bg, fg = mapping.get(st, ("st_none", "#374151", "#D1D5DB"))
        suffix = f"  [{self.dev_status.backend}]" if self.dev_status.backend else ""
        self.status_badge.configure(text=self.t(key) + suffix, fg_color=bg, text_color=fg)

    # ------------------------------------------------------------------
    # Patch & Flash Actions
    # ------------------------------------------------------------------

    def _collect_mod_params(self) -> dict:
        return {
            "stick_dz": round(self.sld_stick.get() * 2) / 2,
            "trigger_dz": round(self.sld_trig.get() * 2) / 2,
            "mode2_rumble_pct": int(round(self.sld_m2_rumble.get() / 5.0) * 5),
            "ble_poll_ms": 2 if bool(self.chk_fast_ble.get()) else 4,
            "connect_only_adv": bool(self.chk_conn_adv.get()),
            "suppress_service_changed": bool(self.chk_srv_chg.get()),
            "shortcuts": dict(self.slot_values),
        }

    def _on_save_only(self) -> None:
        if self.fw_mode != "v23" or not self.fw_path:
            messagebox.showwarning(self.t("title"), self.t("err_need_v23"))
            return

        params = self._collect_mod_params()
        default_name = (
            "v2.3-xbox-v4.6-tesla-mod.bin"
            if (params["connect_only_adv"] and not params["suppress_service_changed"])
            else "v2.3-xbox-v4.6-mod.bin"
        )
        out_path = filedialog.asksaveasfilename(
            title=self.t("btn_save"),
            defaultextension=".bin",
            initialfile=default_name,
            filetypes=[("Firmware Binary", "*.bin")],
        )
        if not out_path:
            return

        try:
            raw = Path(self.fw_path).read_bytes()
            patched, sha = patch_v23.patch_firmware_bytes(raw, **params)
            Path(out_path).write_bytes(patched)
            self._log(
                f"[OK] Saved {out_path} (Stick={params['stick_dz']:.1f}%, Trig={params['trigger_dz']:.1f}%, "
                f"M2Rumble={params['mode2_rumble_pct']}%, BLE={1000 // params['ble_poll_ms']}Hz, "
                f"CustomShortcuts={'YES' if self._is_custom_shortcuts() else 'DEFAULT'}, "
                f"SHA-256={sha[:16]}...)"
            )
            messagebox.showinfo(self.t("save_ok_title"), self.t("save_ok_msg").format(path=out_path, sha=sha))
        except Exception as exc:
            self._log(f"[ERROR] {exc}")
            messagebox.showerror(self.t("title"), str(exc))

    def _on_flash_click(self) -> None:
        if self.is_flashing:
            return
        if not self.fw_path or not Path(self.fw_path).is_file():
            messagebox.showwarning(self.t("title"), self.t("err_no_fw"))
            return
        if self.fw_mode in ("html", "error"):
            messagebox.showwarning(self.t("title"), self.lbl_fw_status.cget("text"))
            return

        st = usb_flasher.detect_device()
        self.dev_status = st
        self._render_device_status()

        if st.state in ("sdp_fr", "sdp_unknown") and (not self.fl_path or not Path(self.fl_path).is_file()):
            messagebox.showwarning(self.t("title"), self.t("err_no_fl"))
            return

        if not messagebox.askyesno(self.t("confirm_title"), self.t("confirm_msg")):
            return

        self.is_flashing = True
        self.btn_flash.configure(state="disabled", text=self.t("btn_flashing"))
        self.btn_save.configure(state="disabled")
        self.progress.set(0.02)

        params = self._collect_mod_params()
        threading.Thread(
            target=self._flash_worker,
            args=(self.fw_path, self.fw_mode, self.fl_path, params),
            daemon=True,
        ).start()

    def _flash_worker(
        self,
        fw_path: str,
        fw_mode: str,
        fl_path: str,
        params: dict,
    ) -> None:
        def log(m: str) -> None:
            self.after(0, lambda: self._log(m))

        def prog(p: float) -> None:
            self.after(0, lambda: self.progress.set(max(0.0, min(1.0, p))))

        try:
            raw = Path(fw_path).read_bytes()
            if fw_mode == "v23":
                log(
                    f"Patching v2.3-final.bin (Stick={params['stick_dz']:.1f}%, Trig={params['trigger_dz']:.1f}%, "
                    f"M2Rumble={params['mode2_rumble_pct']}%, BLE={1000 // params['ble_poll_ms']}Hz, "
                    f"ConnADV={'ON' if params['connect_only_adv'] else 'OFF'}, "
                    f"SuppressSC={'ON' if params['suppress_service_changed'] else 'OFF'})..."
                )
                fw_bytes, sha = patch_v23.patch_firmware_bytes(raw, **params)
                log(f"Patched in memory! SHA-256: {sha}")
            else:
                fw_bytes = raw
                log(f"Using custom firmware as-is ({len(fw_bytes):,} bytes).")

            prog(0.05)
            fl_bytes = Path(fl_path).read_bytes() if (fl_path and Path(fl_path).is_file()) else None
            usb_flasher.flash_firmware_full(fw_bytes, fl_bytes, log_cb=log, progress_cb=prog)
            self.after(0, lambda: self._on_flash_done(True, ""))
        except Exception as exc:
            log(f"[ERROR] {exc}")
            self.after(0, lambda: self._on_flash_done(False, str(exc)))

    def _on_flash_done(self, ok: bool, err: str) -> None:
        self.is_flashing = False
        self.btn_save.configure(state="normal")
        self.btn_flash.configure(
            state="normal",
            text=self.t("btn_flash_direct") if self.fw_mode == "custom" else self.t("btn_flash"),
        )
        if ok:
            messagebox.showinfo(self.t("flash_ok_title"), self.t("flash_ok_msg"))
        else:
            self.progress.set(0.0)
            messagebox.showerror(self.t("flash_err_title"), err)


def main() -> None:
    app = StadiaModFlasherApp()
    app.mainloop()


if __name__ == "__main__":
    main()
