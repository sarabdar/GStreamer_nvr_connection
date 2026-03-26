import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gst

Gst.init(None)

elements = [
    "rtspsrc",
    "rtph264depay",
    "h264parse",
    "nvh264dec",
    "videoconvert",
    "fpsdisplaysink",
    "autovideosink",
    "rtppcmudepay",
    "mulawdec",
    "audioconvert",
    "autoaudiosink"
]

print("Checking GStreamer elements:")
for el_name in elements:
    el = Gst.ElementFactory.make(el_name, "test")
    if el is None:
        print(f"FAILED: {el_name}")
    else:
        print(f"OK: {el_name}")
