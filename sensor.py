import ctypes as C
import ctypes.util
import struct
from contextlib import contextmanager

USB_VENDOR = 0x199E
USB_PRODUCT = 0x9405
FIRMWARE_ID = 1217
SENSOR_ID = b"\x00\xbf"

NORMAL = {
    0x31C8: 0x00FE,
    0x31CA: 0x0001,
    0x31CC: 0x0FFF,
    0x31D0: 0x00FF,
    0x31D2: 0x0000,
    0x31D4: 0x0FFF,
    0x31E2: 0x0000,
    0x31EA: 0x0000,
}


def timing(q=265, end=243):
    if not 220 <= q <= 310 or not 231 <= end <= 243:
        raise ValueError("Timing outside tested search range")
    return {
        0x31C8: 0,
        0x31CA: q + 1,
        0x31CC: end,
        0x31D0: 0,
        0x31D2: q,
        0x31D4: end + 1,
        0x31E2: 0x0FFF,
        0x31EA: 0x0FFF,
    }


@contextmanager
def sensor():
    lib = C.CDLL(ctypes.util.find_library("usb-1.0"))
    handle = C.c_void_p
    integer = C.c_int

    def bind(name, args, result):
        fn = getattr(lib, name)
        fn.argtypes = args
        fn.restype = result
        return fn

    init = bind("libusb_init", [C.POINTER(handle)], integer)
    open_device = bind("libusb_open_device_with_vid_pid",
                       [handle, C.c_uint16, C.c_uint16], handle)
    close = bind("libusb_close", [handle], None)
    exit_usb = bind("libusb_exit", [handle], None)
    control = bind("libusb_control_transfer",
                   [handle, C.c_uint8, C.c_uint8, C.c_uint16,
                    C.c_uint16, handle, C.c_uint16, C.c_uint], integer)
    ctx = handle()
    if init(C.byref(ctx)):
        raise RuntimeError("libusb initialization failed")
    camera = open_device(ctx, USB_VENDOR, USB_PRODUCT)
    try:
        if not camera:
            raise RuntimeError("Compatible USB camera not found")

        def transfer(direction, request, value, index, data):
            n = len(data) if isinstance(data, bytes) else data
            buf = C.create_string_buffer(data, n) if isinstance(data, bytes) else C.create_string_buffer(n)
            received = control(camera, direction, request, value,
                               index, buf, n, 1500)
            if received != n:
                raise RuntimeError(f"USB request {request:#x}: {received}, expected {n}")
            return buf.raw[:received]

        def read(address):
            transfer(0x40, 0x18, 0x20, 1, struct.pack(">H", address))
            data = transfer(0xC0, 0x18, 0x20, 1, 2)
            return int.from_bytes(data, "little")

        def write(address, value):
            data = struct.pack(">H", address) + struct.pack("<H", value)
            transfer(0x40, 0x18, 0x20, 0, data)
            if read(address) != value:
                raise RuntimeError(f"Readback failed at {address:#06x}")

        version = int.from_bytes(transfer(0xC0, 1, 0, 0, 4), "little")
        if version != FIRMWARE_ID or read(0x3148) != int.from_bytes(SENSOR_ID, "little"):
            raise RuntimeError("Firmware or sensor identity mismatch")
        yield read, write
    finally:
        if camera:
            close(camera)
        exit_usb(ctx)


@contextmanager
def short_exposure(read, write, q=265, end=243):
    saved = {address: read(address) for address in NORMAL}
    if saved != NORMAL:
        raise RuntimeError("Unexpected timing bank; no writes performed")
    changed = []
    try:
        for address, value in timing(q, end).items():
            if value != saved[address]:
                changed.append(address)
                write(address, value)
        yield
    finally:
        failures = []
        for address in reversed(changed):
            try:
                write(address, saved[address])
            except Exception as error:
                failures.append(f"{address:#06x}: {error}")
        for address, value in saved.items():
            try:
                if read(address) != value:
                    failures.append(f"{address:#06x}: restore mismatch")
            except Exception as error:
                failures.append(f"{address:#06x}: {error}")
        if failures:
            raise RuntimeError("Timing restoration failed: " + "; ".join(failures))
