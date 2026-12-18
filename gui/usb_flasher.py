"""
Dual-backend NXP i.MX RT1060 SDP & Flashloader USB flasher for Google Stadia Controller.

Supports BOTH:
  - Native Windows HID (hidapi / hid.dll) -> works out-of-the-box without Zadig!
  - WinUSB (pyusb + libusb-package)       -> works on PCs that already installed WinUSB via Zadig!

No proprietary firmware or flashloader binaries are bundled; the user selects
`v2.3-final.bin` and `restricted_ivt_flashloader.bin` locally.
"""

from __future__ import annotations

import base64
import ctypes
import struct
import sys
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

# Optional USB backends (at least one should be installed)
try:
    import hid as _hidapi  # type: ignore
except Exception:
    _hidapi = None

try:
    import usb.core  # type: ignore
    import usb.util  # type: ignore
except Exception:
    usb = None  # type: ignore

_LIBUSB_BACKEND = None
if usb is not None:
    try:
        import libusb_package  # type: ignore
        _LIBUSB_BACKEND = libusb_package.get_libusb1_backend()
    except Exception:
        _LIBUSB_BACKEND = None

# USB VID:PID constants
VID_NXP_SDP = 0x1FC9
PID_NXP_SDP = 0x0135

VID_FLASHLOADER = 0x15A2
PID_FLASHLOADER = 0x0073

VID_GOOGLE = 0x18D1
PID_STADIA_BOOTLOADER = 0x946B
PID_STADIA_OEM = 0x9400

VID_MICROSOFT = 0x045E
PID_XBOX_V23 = 0x02B2

MCU_TYPES = {
    0x6C0000: "i.MX RT106x A0",
    0x6C0001: "i.MX RT106x A1",
}

FLASH_TYPES = {
    0x17C8: "GigaDevice 16MB",
    0x17EF: "Winbond 16MB",
}

# Standard 512-byte NXP FlexSPI Configuration Blocks (hardware LUT tables, no proprietary code)
FCB_GET_VENDOR_ID = base64.b64decode(
    "RkNGQgAEAVYAAAAAAQMDAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAABBAUAAAAAAAAAAAAAAIAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAyAAAAAAAAAAAAAACQBBgwBCQAAAAAAAAAAAAABQQEJAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAGBAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAEGAgAAAAAAAAAAAAAAACQBBAw"
    "BCQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACBBgIBCAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAGAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAEAAA"
    "AQAAAAAAAQAAAAEAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
)

FCB_W25Q128JW = base64.b64decode(
    "RkNGQgAEAVYAAAAAAQMDAAEAAAABBgAAAgAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAABBAUAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAyAAAAAAAAAAAAAADrBBgKBjIEJgAAAAAAAAAABQQEJAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAGBAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAACAEGAgAAAAAAAAAAAAAAAAxBAEg"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAANgEGAgAAAAAAAAAAAAAAAACBBgIBCAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAGAEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAABAAAAEAAA"
    "AQAAAAAAAQAAAAEAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
)


class FlashError(Exception):
    """Raised when SDP, Flashloader, or USB I/O fails."""


@dataclass
class DeviceStatus:
    state: str  # "sdp_fr", "sdp_sp", "sdp_unknown", "flashloader", "bootloader", "xbox_usb", "stadia_usb", "none"
    vid: int = 0
    pid: int = 0
    product: str = ""
    backend: str = ""  # "hidapi" or "pyusb"


# ---------------------------------------------------------------------------
# Windows hid.dll helper for exact OutputReportByteLength
# ---------------------------------------------------------------------------

def _win_output_report_length(device_path: bytes | str) -> Optional[int]:
    if sys.platform != "win32":
        return None
    try:
        from ctypes import wintypes

        class _HIDP_CAPS(ctypes.Structure):
            _fields_ = [
                ("Usage", wintypes.USHORT),
                ("UsagePage", wintypes.USHORT),
                ("InputReportByteLength", wintypes.USHORT),
                ("OutputReportByteLength", wintypes.USHORT),
                ("FeatureReportByteLength", wintypes.USHORT),
                ("Reserved", wintypes.USHORT * 17),
                ("NumberLinkCollectionNodes", wintypes.USHORT),
                ("NumberInputButtonCaps", wintypes.USHORT),
                ("NumberInputValueCaps", wintypes.USHORT),
                ("NumberInputDataIndices", wintypes.USHORT),
                ("NumberOutputButtonCaps", wintypes.USHORT),
                ("NumberOutputValueCaps", wintypes.USHORT),
                ("NumberOutputDataIndices", wintypes.USHORT),
                ("NumberFeatureButtonCaps", wintypes.USHORT),
                ("NumberFeatureValueCaps", wintypes.USHORT),
                ("NumberFeatureDataIndices", wintypes.USHORT),
            ]

        hid_dll = ctypes.WinDLL("hid.dll")
        hid_dll.HidD_GetPreparsedData.restype = wintypes.BOOL
        hid_dll.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE)]
        hid_dll.HidD_FreePreparsedData.restype = wintypes.BOOL
        hid_dll.HidD_FreePreparsedData.argtypes = [wintypes.HANDLE]
        hid_dll.HidP_GetCaps.restype = ctypes.c_long
        hid_dll.HidP_GetCaps.argtypes = [wintypes.HANDLE, ctypes.c_void_p]

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        path_str = device_path.decode("utf-8", errors="ignore").rstrip("\x00") if isinstance(device_path, bytes) else device_path
        handle = kernel32.CreateFileW(path_str, 0xC0000000, 0x3, None, 3, 0, None)
        if handle in (-1, 0xFFFFFFFFFFFFFFFF):
            return None
        try:
            preparsed = wintypes.HANDLE()
            if not hid_dll.HidD_GetPreparsedData(handle, ctypes.byref(preparsed)) or not preparsed:
                return None
            try:
                caps = _HIDP_CAPS()
                if hid_dll.HidP_GetCaps(preparsed, ctypes.byref(caps)) == 1:
                    return int(caps.OutputReportByteLength)
                return None
            finally:
                hid_dll.HidD_FreePreparsedData(preparsed)
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Dual HID Transport (hidapi + pyusb/libusb)
# ---------------------------------------------------------------------------

class _HidApiTransport:
    """Native OS HID transport using hidapi (works on Windows without Zadig)."""

    def __init__(self, vid: int, pid: int, default_out_len: int):
        if _hidapi is None:
            raise FlashError("hidapi not available")
        infos = _hidapi.enumerate(vid, pid)
        if not infos:
            raise FlashError(f"HID device {vid:04x}:{pid:04x} not found via hidapi")
        info = infos[0]
        for item in infos:
            if (item.get("usage_page") or 0) == 0xFF00:
                info = item
                break
        path = info["path"]
        self._dev = _hidapi.device()
        self._dev.open_path(path)
        out_len = _win_output_report_length(path)
        self._out_len = out_len if (out_len and out_len > 0) else default_out_len

    def write_report(self, report: bytes) -> None:
        data = bytes(report)
        if len(data) < self._out_len:
            data += b"\x00" * (self._out_len - len(data))
        res = self._dev.write(data)
        if res < 0:
            raise FlashError("hidapi write_report failed")

    def read_report(self, timeout_s: float = 2.0) -> bytes:
        timeout_ms = max(1, int(timeout_s * 1000))
        data = self._dev.read(4096, timeout_ms)
        if not data:
            raise FlashError("hidapi read_report timed out — try replugging the controller")
        return bytes(data)

    def close(self) -> None:
        try:
            self._dev.close()
        except Exception:
            pass


class _PyUsbTransport:
    """PyUSB / libusb transport (works with WinUSB via Zadig on Windows and natively on Linux)."""

    def __init__(self, vid: int, pid: int, strip_report_id: bool = False):
        if usb is None:
            raise FlashError("pyusb not available")
        dev = usb.core.find(idVendor=vid, idProduct=pid, backend=_LIBUSB_BACKEND)
        if dev is None:
            raise FlashError(f"USB device {vid:04x}:{pid:04x} not found via libusb")
        self._dev = dev
        self._strip_id = strip_report_id
        self._stop = False
        self._queue: list[bytes] = []
        self._ev = threading.Event()
        self._lock = threading.Lock()

        try:
            if dev.is_kernel_driver_active(0):
                dev.detach_kernel_driver(0)
        except Exception:
            pass

        try:
            dev.set_configuration()
        except Exception:
            pass

        cfg = dev.get_active_configuration()
        intf = usb.util.find_descriptor(cfg, bInterfaceClass=3)
        if intf is None:
            raise FlashError("No HID interface found on USB device")

        self._in_ep = None
        self._out_ep = None
        for ep in intf:
            if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_INTR:
                if usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_IN:
                    self._in_ep = ep
                elif usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT:
                    self._out_ep = ep

        if self._in_ep is None:
            raise FlashError("No HID IN endpoint found")

        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self) -> None:
        while not self._stop:
            try:
                pkt = self._dev.read(self._in_ep.bEndpointAddress, self._in_ep.wMaxPacketSize, 500)
                with self._lock:
                    if len(self._queue) >= 32:
                        self._queue.pop(0)
                    self._queue.append(bytes(pkt))
                    self._ev.set()
            except Exception as exc:
                if "timed out" in str(exc).lower() or getattr(exc, "errno", None) in (110, 60, 10060):
                    continue
                return

    def write_report(self, report: bytes) -> None:
        data = bytes(report)
        if self._out_ep is not None:
            payload = data[1:] if (self._strip_id and len(data) > 1) else data
            self._dev.write(self._out_ep.bEndpointAddress, payload, timeout=3000)
        else:
            report_id = data[0]
            payload = data[1:] if (self._strip_id and len(data) > 1) else data
            self._dev.ctrl_transfer(
                usb.util.CTRL_TYPE_CLASS | usb.util.CTRL_RECIPIENT_INTERFACE | usb.util.CTRL_OUT,
                0x09,  # SET_REPORT
                0x0200 | report_id,
                0x00,
                payload,
                timeout=3000,
            )

    def read_report(self, timeout_s: float = 2.0) -> bytes:
        deadline = time.monotonic() + timeout_s
        while True:
            with self._lock:
                if self._queue:
                    return self._queue.pop(0)
                self._ev.clear()
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise FlashError("USB read_report timed out — try replugging the controller")
            self._ev.wait(rem)

    def close(self) -> None:
        self._stop = True
        try:
            usb.util.dispose_resources(self._dev)
        except Exception:
            pass


def _open_transport(vid: int, pid: int, default_out_len: int, strip_id_for_pyusb: bool):
    """Try native hidapi first (zero-driver Windows HID), then fallback to pyusb/WinUSB."""
    errors = []
    if _hidapi is not None:
        try:
            return _HidApiTransport(vid, pid, default_out_len), "hidapi"
        except Exception as exc:
            errors.append(f"hidapi: {exc}")
    if usb is not None:
        try:
            return _PyUsbTransport(vid, pid, strip_report_id=strip_id_for_pyusb), "pyusb"
        except Exception as exc:
            errors.append(f"pyusb: {exc}")
    raise FlashError(f"Could not open USB device {vid:04x}:{pid:04x} ({'; '.join(errors)})")


# ---------------------------------------------------------------------------
# Live Device Detection
# ---------------------------------------------------------------------------

def detect_device() -> DeviceStatus:
    """Detect Stadia controller state across both hidapi and pyusb without blocking."""
    targets = [
        (VID_FLASHLOADER, PID_FLASHLOADER, "flashloader"),
        (VID_NXP_SDP, PID_NXP_SDP, "sdp"),
        (VID_GOOGLE, PID_STADIA_BOOTLOADER, "bootloader"),
        (VID_MICROSOFT, PID_XBOX_V23, "xbox_usb"),
        (VID_GOOGLE, PID_STADIA_OEM, "stadia_usb"),
    ]

    # 1. Check hidapi first (fast, non-intrusive)
    if _hidapi is not None:
        for vid, pid, kind in targets:
            try:
                infos = _hidapi.enumerate(vid, pid)
                if infos:
                    prod = (infos[0].get("product_string") or "").strip()
                    return _classify(kind, vid, pid, prod, "hidapi")
            except Exception:
                pass

    # 2. Check pyusb / libusb (WinUSB via Zadig)
    if usb is not None:
        for vid, pid, kind in targets:
            try:
                dev = usb.core.find(idVendor=vid, idProduct=pid, backend=_LIBUSB_BACKEND)
                if dev is not None:
                    prod = ""
                    try:
                        prod = (dev.product or "").strip()
                    except Exception:
                        pass
                    try:
                        usb.util.dispose_resources(dev)
                    except Exception:
                        pass
                    return _classify(kind, vid, pid, prod, "pyusb")
            except Exception:
                pass

    return DeviceStatus(state="none")


def _classify(kind: str, vid: int, pid: int, prod: str, backend: str) -> DeviceStatus:
    if kind == "sdp":
        upper = prod.upper()
        if "FR" in upper:
            return DeviceStatus("sdp_fr", vid, pid, prod or "FR Blank RT Family", backend)
        if "SP" in upper:
            return DeviceStatus("sdp_sp", vid, pid, prod or "SP Blank RT Family", backend)
        return DeviceStatus("sdp_unknown", vid, pid, prod or "NXP SDP (1FC9:0135)", backend)
    return DeviceStatus(kind, vid, pid, prod, backend)


# ---------------------------------------------------------------------------
# NXP SDP & Flashloader Protocol Implementation
# ---------------------------------------------------------------------------

class _SDPClient:
    CMD_WRITE_FILE = 0x0404
    CMD_JUMP_ADDRESS = 0x0B0B

    def __init__(self, transport):
        self.tr = transport

    def _send_cmd(self, cmd_type: int, addr: int, fmt: int, count: int) -> None:
        pkt = struct.pack(">BHIBIIB", 1, cmd_type, addr, fmt, count, count, 0)
        self.tr.write_report(pkt)

    def write_file(self, addr: int, data: bytes, progress_cb: Optional[Callable[[float], None]] = None) -> int:
        self._send_cmd(self.CMD_WRITE_FILE, addr, 0, len(data))
        sent = 0
        total = len(data)
        while sent < total:
            chunk = data[sent:sent + 1024]
            if len(chunk) < 1024:
                chunk += b"\x00" * (1024 - len(chunk))
            self.tr.write_report(b"\x02" + chunk)
            sent += 1024
            if progress_cb:
                progress_cb(min(1.0, sent / max(1, total)))

        for _ in range(16):
            resp = self.tr.read_report(1.0)
            if resp and resp[0] == 0x03:
                continue
            if resp and resp[0] == 0x04 and len(resp) >= 5:
                return struct.unpack(">I", resp[1:5])[0]
        raise FlashError("Did not receive SDP completion status")

    def jump_address(self, addr: int) -> None:
        self._send_cmd(self.CMD_JUMP_ADDRESS, addr, 0, 0)


class _FlashloaderClient:
    CMD_FLASH_ERASE_REGION = 0x02
    CMD_READ_MEMORY = 0x03
    CMD_WRITE_MEMORY = 0x04
    CMD_FILL_MEMORY = 0x05
    CMD_RESET = 0x0B
    CMD_CONFIGURE_MEMORY = 0x11

    RESP_GENERIC = 0xA0
    RESP_READ_MEMORY = 0xA3

    def __init__(self, transport):
        self.tr = transport

    def _send_frame(self, report_id: int, data: bytes) -> None:
        pkt = struct.pack("<BBH", report_id, 0, len(data)) + data
        self.tr.write_report(pkt)

    def _recv_frame(self, timeout_s: float = 5.0) -> tuple[int, bytes]:
        rep = self.tr.read_report(timeout_s)
        if len(rep) < 4:
            raise FlashError("Short HID frame from flashloader")
        _unk, size = struct.unpack("<BH", rep[1:4])
        return rep[0], rep[4:4 + size]

    def _handle_resp(self, resp: bytes) -> bool:
        tag, flags, _res, nparams = struct.unpack("<BBBB", resp[:4])
        params = [struct.unpack("<I", resp[4 + i * 4:8 + i * 4])[0] for i in range(nparams)]
        if tag == self.RESP_GENERIC and params and params[0] != 0:
            raise FlashError(f"Flashloader command 0x{params[1]:02x} failed (status 0x{params[0]:x})")
        if tag == self.RESP_READ_MEMORY and params and params[0] != 0:
            raise FlashError(f"Flashloader ReadMemory failed (status 0x{params[0]:x})")
        return bool(flags & 1)

    def _recv_response(self) -> bytes:
        buf = bytearray()
        while True:
            rid, payload = self._recv_frame(5.0)
            if rid == 0x03:
                if not self._handle_resp(payload):
                    return bytes(buf)
            elif rid == 0x04:
                buf.extend(payload)

    def _send_cmd(self, tag: int, flags: int, params: list[int]) -> None:
        cmd = struct.pack("<BBBB", tag, flags, 0, len(params))
        for p in params:
            cmd += struct.pack("<I", p)
        self._send_frame(1, cmd)

    def read_memory(self, addr: int, size: int) -> bytes:
        self._send_cmd(self.CMD_READ_MEMORY, 0, [addr, size, 0])
        return self._recv_response()

    def read32(self, addr: int) -> int:
        data = self.read_memory(addr, 4)
        if len(data) != 4:
            raise FlashError(f"Short read32 at 0x{addr:08x}")
        return struct.unpack("<I", data)[0]

    def fill_memory(self, addr: int, size: int, pattern: int) -> None:
        self._send_cmd(self.CMD_FILL_MEMORY, 0, [addr, size, pattern])
        self._recv_response()

    def set32(self, addr: int, value: int) -> None:
        self.fill_memory(addr, 4, value)

    def configure_memory(self, mem_type: int, addr: int) -> None:
        self._send_cmd(self.CMD_CONFIGURE_MEMORY, 0, [mem_type, addr])
        self._recv_response()

    def flash_erase_region(
        self, addr: int, size: int, progress_cb: Optional[Callable[[float], None]] = None
    ) -> None:
        done = 0
        total = size
        while size > 0:
            step = 0x4000 if size > 0x4000 else size
            self._send_cmd(self.CMD_FLASH_ERASE_REGION, 0, [addr, step, 0])
            self._recv_response()
            addr += step
            size -= step
            done += step
            if progress_cb:
                progress_cb(min(1.0, done / max(1, total)))

    def write_memory(
        self, addr: int, data: bytes, progress_cb: Optional[Callable[[float], None]] = None
    ) -> None:
        self._send_cmd(self.CMD_WRITE_MEMORY, 1, [addr, len(data), 0])
        self._recv_response()
        sent = 0
        total = len(data)
        while sent < total:
            chunk = data[sent:sent + 512]
            self._send_frame(2, chunk)
            sent += len(chunk)
            if progress_cb:
                progress_cb(min(1.0, sent / max(1, total)))
        self._recv_response()

    def reset(self) -> None:
        self._send_cmd(self.CMD_RESET, 0, [])
        self._recv_response()


def _parse_firmware_partition(fw: bytes) -> tuple[bool, int, str, int, int]:
    """Validate Stadia firmware BuildInfo and return (bootable, ivt_off, part_name, part_off, slot)."""
    bootable = struct.unpack(">I", fw[0:4])[0] == 0xD1002041
    bi_off = 0x1400 if bootable else 0x400
    if len(fw) < bi_off + 0x100:
        raise FlashError("Firmware image is too small or invalid")
    header, _unk, size = struct.unpack("<III", fw[bi_off:bi_off + 12])
    (footer,) = struct.unpack("<I", fw[bi_off + 0xFC:bi_off + 0x100])
    if header != 0x747315A2 or footer != 0x4786CD88 or size != 0x100:
        raise FlashError("Invalid Stadia firmware BuildInfo header/footer")

    reset_off = 0x1004 if bootable else 4
    (reset_addr,) = struct.unpack("<I", fw[reset_off:reset_off + 4])
    if 0x60040000 <= reset_addr <= 0x60800000:
        return bootable, 0, "Application A", 0x60040000, 1
    if 0x60840000 <= reset_addr <= 0x61000000:
        return bootable, 0, "Application B", 0x60840000, 2
    raise FlashError(f"Unsupported firmware partition (reset handler 0x{reset_addr:08x})")


def _write_flash_reg(fl: _FlashloaderClient, reg: int, val: int, mask: bool = False) -> None:
    if mask:
        cur = fl.read32(0x402A8000 + reg)
        val = cur | val
        if val == cur:
            return
    fl.set32(0x402A8000 + reg, val)


def _detect_and_setup_flash(fl: _FlashloaderClient, log_cb: Callable[[str], None]) -> None:
    mcu = fl.read32(0x400D8260)
    if mcu not in MCU_TYPES:
        raise FlashError(f"Unknown MCU ID: 0x{mcu:08x}")
    log_cb(f"MCU: {MCU_TYPES[mcu]} (0x{mcu:06x})")

    fl.write_memory(0x2000, FCB_GET_VENDOR_ID)
    fl.configure_memory(9, 0x2000)

    _write_flash_reg(fl, 0x80, 0x80000000, True)
    _write_flash_reg(fl, 0x14, 0x1E, True)
    _write_flash_reg(fl, 0xA0, 0)
    _write_flash_reg(fl, 0xB8, 1)
    _write_flash_reg(fl, 0xBC, 1)
    _write_flash_reg(fl, 0xA4, 2)
    _write_flash_reg(fl, 0xB0, 1)
    flash_id = fl.read32(0x402A8100)

    if flash_id not in FLASH_TYPES:
        raise FlashError(f"Unknown QSPI Flash ID: 0x{flash_id:04x}")
    log_cb(f"QSPI Flash: {FLASH_TYPES[flash_id]} (0x{flash_id:04x})")

    if flash_id == 0x17C8:  # GigaDevice 16MB
        fl.set32(0x2000, 0xC0000206)
    else:  # Winbond 16MB
        fl.write_memory(0x2000, FCB_W25Q128JW)
    fl.configure_memory(9, 0x2000)


def flash_firmware_full(
    firmware_bytes: bytes,
    flashloader_bytes: Optional[bytes],
    log_cb: Callable[[str], None],
    progress_cb: Callable[[float], None],
) -> None:
    """
    End-to-end flash:
      1) If controller is in SDP (1FC9:0135), loads `restricted_ivt_flashloader.bin` & waits for 15A2:0073.
      2) In Flashloader (15A2:0073), initializes QSPI flash, erases target slot, writes firmware, and resets.
    """
    bootable, ivt_off, part_name, part_off, slot = _parse_firmware_partition(firmware_bytes)
    log_cb(f"Firmware validated: {part_name} @ 0x{part_off:08x} ({len(firmware_bytes):,} bytes)")

    status = detect_device()
    if status.state == "sdp_sp":
        raise FlashError("Controller is still SP (locked). Unlock FR eFuse first via wxl0055/stadia-fuse-tool.")

    # Step A: Load flashloader if currently in SDP mode
    if status.state in ("sdp_fr", "sdp_unknown"):
        if not flashloader_bytes:
            raise FlashError("Controller is in SDP mode — please select restricted_ivt_flashloader.bin first.")
        log_cb(f"SDP device detected ({status.product}) via {status.backend}. Loading flashloader...")
        tr, backend = _open_transport(VID_NXP_SDP, PID_NXP_SDP, default_out_len=1025, strip_id_for_pyusb=False)
        try:
            sdp = _SDPClient(tr)
            res = sdp.write_file(
                0x20000000,
                flashloader_bytes,
                progress_cb=lambda p: progress_cb(0.05 + p * 0.15),
            )
            log_cb(f"SDP load complete (status 0x{res:08x}, backend={backend}). Jumping to flashloader...")
            sdp.jump_address(0x20000400)
        finally:
            tr.close()

        # Wait up to 12 seconds for Flashloader (15A2:0073) to enumerate
        log_cb("Waiting for Flashloader (15A2:0073) to reconnect...")
        deadline = time.monotonic() + 12.0
        found = False
        while time.monotonic() < deadline:
            time.sleep(0.4)
            st = detect_device()
            if st.state == "flashloader":
                found = True
                break
        if not found:
            raise FlashError(
                "Timed out waiting for Flashloader (15A2:0073). "
                "If using Zadig/WinUSB, make sure WinUSB is installed for 15A2:0073 too."
            )
        time.sleep(0.4)
    elif status.state != "flashloader":
        raise FlashError(
            f"Controller is not in SDP or Flashloader mode (current state: {status.state}). "
            "Enter SDP mode first."
        )

    progress_cb(0.22)

    # Step B: Flash firmware in Flashloader mode (auto-handle strip_id for pyusb if needed)
    tr = None
    fl = None
    backend = ""
    last_err = None
    for strip_id in (True, False):
        backend = ""
        try:
            tr, backend = _open_transport(
                VID_FLASHLOADER, PID_FLASHLOADER, default_out_len=516, strip_id_for_pyusb=strip_id
            )
            fl = _FlashloaderClient(tr)
            _detect_and_setup_flash(fl, log_cb)
            log_cb(f"Flashloader ready (backend={backend})")
            break
        except Exception as exc:
            last_err = exc
            if tr is not None:
                tr.close()
                tr = None
            fl = None
            if backend == "hidapi":
                break

    if fl is None or tr is None:
        raise FlashError(f"Failed to initialize Flashloader: {last_err}")

    try:
        log_cb("Clearing GPR boot flags...")
        fl.set32(0x400F8030, 0)
        fl.set32(0x400F8034, 0)
        fl.set32(0x400F8038, 0)

        if bootable:
            log_cb("Flashing IVT header...")
            ivt = firmware_bytes[ivt_off:ivt_off + 0x1000]
            fl.flash_erase_region(0x60001000, len(ivt))
            fl.write_memory(0x60001000, ivt)

        log_cb(f"Erasing {part_name} (0x{part_off:08x}, {len(firmware_bytes):,} bytes)...")
        fl.flash_erase_region(
            part_off,
            len(firmware_bytes),
            progress_cb=lambda p: progress_cb(0.25 + p * 0.25),
        )

        log_cb(f"Writing firmware to {part_name}...")
        fl.write_memory(
            part_off,
            firmware_bytes,
            progress_cb=lambda p: progress_cb(0.50 + p * 0.45),
        )

        if slot in (1, 2):
            fl.set32(0x400F8038, slot)

        log_cb("Resetting controller...")
        fl.reset()
        progress_cb(1.0)
        log_cb("Done! Controller is rebooting. Pair via Stadia + Y (orange blink).")
    finally:
        tr.close()
