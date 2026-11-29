import argparse
import subprocess
import time
from pathlib import Path

from sensor import sensor, short_exposure, USB_VENDOR, USB_PRODUCT

WIDTH, HEIGHT = 2048, 1536
FRAME_BYTES = WIDTH * HEIGHT * 2


def find_camera():
    devices = []
    for p in Path("/sys/bus/usb/devices").glob("*"):
        try:
            vid = int((p / "idVendor").read_text(), 16)
            pid = int((p / "idProduct").read_text(), 16)
            if (vid, pid) == (USB_VENDOR, USB_PRODUCT):
                devices.append(p)
        except OSError:
            continue
    if len(devices) != 1:
        raise RuntimeError("Connect exactly one compatible USB camera")
    if devices[0].resolve() not in Path("/sys/class/video4linux/video0/device").resolve().parents:
        raise RuntimeError("Expected compatible camera at /dev/video0")
    for node in Path("/sys/class/video4linux").glob("video*"):
        if devices[0].resolve() in (node / "device").resolve().parents:
            if subprocess.run(["fuser", "/dev/" + node.name],
                              capture_output=True, timeout=5).returncode != 1:
                raise RuntimeError("Close the camera viewer first")
    return (devices[0] / "serial").read_text().strip()


def capture(output, count):
    import gi
    import re
    gi.require_version("Aravis", "0.6")
    from gi.repository import Aravis as A

    serial = find_camera()
    A.update_device_list()
    ids = [A.get_device_id(i) for i in range(A.get_n_devices())
           if A.get_device_serial_nbr(i) == serial]
    if len(ids) != 1:
        raise RuntimeError("Camera not found in Aravis")
    cam = A.Camera.new(ids[0])
    dev = cam.get_device()
    names = ("TriggerMode", "TriggerSelector", "TriggerSource",
             "TriggerActivation", "ExposureAuto", "GainAuto", "StrobeEnable")
    integers = ("ExposureTimeAbsRegister", "IMXLowLatencyTriggerModeRegister",
                "GainRawRegister")
    old = {k: dev.get_string_feature_value(k) for k in names}
    old_int = {k: dev.get_integer_feature_value(k) for k in integers}
    region = tuple(cam.get_region())
    binning = tuple(cam.get_binning())
    pixel_format = cam.get_pixel_format_as_string()
    fps = cam.get_frame_rate()
    if old["TriggerMode"] != "Off":
        raise RuntimeError("Disable the existing trigger mode first")
    process = None
    def v(*args):
        return subprocess.check_output(["v4l2-ctl", "-d", "/dev/video0", *args], text=True, timeout=8)
    original = v("--get-fmt-video")
    size = re.search(r"Width/Height\s*:\s*(\d+)/(\d+)", original)
    fmt = re.search(r"Pixel Format\s*:\s*'([^']+)'", original)
    if not size or not fmt:
        raise RuntimeError("Unable to read V4L2 format")

    def set_feature(name, value):
        dev.set_string_feature_value(name, value)
        if dev.get_string_feature_value(name) != value:
            raise RuntimeError(f"{name} did not accept {value}")

    def set_integer(name, value):
        dev.set_integer_feature_value(name, value)
        if dev.get_integer_feature_value(name) != value:
            raise RuntimeError(f"{name} did not accept {value}")

    try:
        set_feature("TriggerMode", "Off")
        set_feature("StrobeEnable", "Off")
        set_feature("ExposureAuto", "Off")
        set_feature("GainAuto", "Off")
        cam.set_region(0, 0, 640, 480)
        cam.set_binning(1, 1)
        cam.set_pixel_format_from_string("Mono16")
        cam.set_region(0, 0, WIDTH, HEIGHT)
        v("--set-fmt-video=width=2048,height=1536,pixelformat=Y16 ")
        cam.set_frame_rate(30)
        if tuple(cam.get_region()) != (0, 0, WIDTH, HEIGHT) or cam.get_payload() != FRAME_BYTES:
            raise RuntimeError("Full resolution Mono16 unavailable")
        set_feature("TriggerSelector", "FrameStart")
        set_feature("TriggerSource", "Software")
        set_feature("TriggerActivation", "RisingEdge")
        set_integer("GainRawRegister", 96)
        set_integer("IMXLowLatencyTriggerModeRegister", 1)
        set_integer("ExposureTimeAbsRegister", 1)
        set_feature("TriggerMode", "On")
        process = subprocess.Popen(
            ["v4l2-ctl", "-d", "/dev/video0", "--stream-mmap=32",
             "--stream-count="+str(count), "--stream-to="+str(output)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        time.sleep(.6)
        set_feature("TriggerSource", "Software")
        set_integer("ExposureTimeAbsRegister", 1)
        with sensor() as (read, write):
            with short_exposure(read, write):
                for _ in range(count*4+4):
                    if process.poll() is not None:
                        break
                    dev.execute_command("TriggerSoftware")
                    time.sleep(.2)
                if process.poll() is None:
                    raise RuntimeError("Frame acquisition timed out")
                out, err = process.communicate(timeout=5)
                if process.returncode or output.stat().st_size != count*FRAME_BYTES:
                    raise RuntimeError(f"Invalid capture: {err.decode(errors='replace')}")
                print(f"Captured {count} frames, {WIDTH} x {HEIGHT}, Mono16")
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        set_feature("TriggerMode", "Off")
        set_feature("StrobeEnable", "Off")
        v(f"--set-fmt-video=width={size[1]},height={size[2]},pixelformat={fmt[1]}")
        cam.set_region(0, 0, 640, 480)
        cam.set_binning(*binning)
        cam.set_pixel_format_from_string(pixel_format)
        cam.set_region(*region)
        cam.set_frame_rate(fps)
        for k, v in old_int.items():
            if k == "ExposureTimeAbsRegister" and old["ExposureAuto"] != "Off":
                continue
            if k == "GainRawRegister" and old["GainAuto"] != "Off":
                continue
            set_integer(k, v)
        for k in ("TriggerSelector", "TriggerSource", "TriggerActivation",
                  "GainAuto", "ExposureAuto", "StrobeEnable", "TriggerMode"):
            set_feature(k, old[k])
        print("Camera settings restored")


def main():
    parser = argparse.ArgumentParser(description="Capture full resolution IMX252 frames")
    parser.add_argument("--output", type=Path, default=Path("frame.raw"))
    parser.add_argument("--frames", type=int, default=1, choices=range(1, 11), metavar="1..10")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.apply:
        parser.error("Read the README before using --apply")
    if args.output.exists():
        parser.error("Output already exists")
    capture(args.output, args.frames)


if __name__ == "__main__":
    main()
