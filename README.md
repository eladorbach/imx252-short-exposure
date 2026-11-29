# IMX252 short exposure

Temporary sensor timing control for a monochrome Sony IMX252 camera from The Imaging Source.

The original optical response was approximately 15.47 µs. Direct sensor register access reduced it to 1.35–1.45 µs at 2048 × 1536 without changing the camera firmware.

## Requirements

- TIS OEM camera 50-004599 with Sony IMX252, USB ID 199e:9405 and firmware identity 1217.
- Linux with the camera driver installed, V4L2, Python 3, PyGObject, Aravis 0.6 and libusb 1.0.
- USB 3 connection and permission to access the camera.

Tested on Jetson AGX Xavier with Ubuntu 20.04. Other camera implementations using the same sensor may require a different register access method. Do not use the TIS USB requests on an unverified device.

No external controller or illumination circuit is required for the capture example. Software triggering is used.

## Procedure

1. Connect the camera to USB 3 and close any camera viewer. Connect only one compatible camera.
2. Check that the camera is available at /dev/video0:

       lsusb
       v4l2-ctl --list-devices
       v4l2-ctl -d /dev/video0 --get-fmt-video

3. Install the Linux dependencies if they are not already installed:

       sudo apt install python3-gi gir1.2-aravis-0.6 libusb-1.0-0 v4l-utils psmisc

   The TIS camera driver must also be installed separately. Package names vary by distribution.

4. Download the repository and enter its directory:

       git clone https://github.com/eladorbach/imx252-short-exposure.git
       cd imx252-short-exposure

5. Run the test with sufficient ambient light:

       python3 capture.py --apply --output frame.raw

   To capture three frames in one file:

       python3 capture.py --apply --frames 3 --output frames.raw

6. The script configures full resolution Mono16, disables automatic exposure and gain, selects software triggering and enables low latency mode. It requests a nominal exposure of 1 µs, checks the original sensor register values, then applies the timing sequence below. The frame is captured through V4L2.

7. The original timing registers and camera settings are restored when the script exits. Do not unplug the camera or terminate the process forcibly during the test.

Each frame contains 6,291,456 bytes: 2048 × 1536 pixels stored as little endian unsigned 16 bit values. The camera's 12 bit samples occupy the upper bits.

## Sensor registers

The register addresses are 16 bit. The values below are written as two bytes in little endian order.

| Address | Original | Short exposure |
| --- | --- | --- |
| 0x31C8 | 0x00FE | 0x0000 |
| 0x31CA | 0x0001 | 0x010A |
| 0x31CC | 0x0FFF | 0x00F3 |
| 0x31D0 | 0x00FF | 0x0000 |
| 0x31D2 | 0x0000 | 0x0109 |
| 0x31D4 | 0x0FFF | 0x00F4 |
| 0x31E2 | 0x0000 | 0x0FFF |
| 0x31EA | 0x0000 | 0x0FFF |

The individual timing functions are not fully established. The combined configuration has been tested experimentally. The script refuses to write if the camera identity or original timing values do not match.

## Results

The full resolution optical experiments measured response widths of 1.350 and 1.438 µs with the configuration above. A separate timing sweep measured 1.446 µs using a nearby timing value. The measurements represent the full width at half maximum of the optical response to a short illumination pulse. They are not an independently calibrated measurement of exactly 1 µs.

The simplified software trigger example was tested separately: three full resolution Mono16 frames were captured and the original camera settings restored. The exact optical width under software triggering has not been independently measured.

Acquisition at 10 fps passed one 100 frame run without losses. Higher rates and repeated runs showed occasional missing frames; lossless high speed acquisition is not established.

## Caution

This is experimental register access, not a supported camera feature. Save your settings before use. The code checks register readback and attempts restoration even if acquisition fails. A forced termination or loss of USB communication can interrupt restoration. If restoration fails, stop acquisition and power cycle the camera before further use; verify the original register values before repeating the experiment.

## Tests

    python3 -m unittest discover -s tests
