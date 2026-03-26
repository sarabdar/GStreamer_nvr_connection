import gi
import os


gi.require_version('Gst', '1.0')
from gi.repository import Gst, GLib



class NVRStream:
    def __init__(self, rtsp_url, name):
        self.name = name
        self.pipeline = Gst.Pipeline.new(f"pipeline_{name}")

        # --- Source ---
        self.source = Gst.ElementFactory.make("rtspsrc", f"src_{name}")
        self.source.set_property("location", rtsp_url)
        self.source.set_property("latency", 200) # Increased to 200ms to stop the "freeze"
        self.source.set_property("protocols", "tcp")

        
        self.v_depay = Gst.ElementFactory.make("rtph264depay", f"v_depay_{name}")
        self.v_parse = Gst.ElementFactory.make("h264parse", f"v_parse_{name}")
        # It won't work so i would have to fall back to avdec_h264 (CPU)
        self.v_decode = Gst.ElementFactory.make("nvh264dec", f"v_decode_{name}")
        if self.v_decode is None:
            print(f"[{name}] WARNING: nvh264dec not found. Falling back to CPU decoder (avdec_h264).")
            self.v_decode = Gst.ElementFactory.make("avdec_h264", f"v_decode_{name}")
            
        self.v_conv = Gst.ElementFactory.make("videoconvert", f"v_conv_{name}")
        
        # --- Stats Sink ---
        self.v_sink = Gst.ElementFactory.make("fpsdisplaysink", f"v_sink_{name}")
        self.v_sink.set_property("text-overlay", True)
        self.v_sink.set_property("sync", False)
        self.v_sink.set_property("signal-fps-measurements", True)
        self.v_sink.connect("fps-measurements", self.on_fps_measurement)
        
        # Use a standard window for display
        inner_v_sink = Gst.ElementFactory.make("autovideosink", f"inner_v_sink_{name}")
        self.v_sink.set_property("video-sink", inner_v_sink)

        # Add to pipeline
        elements = [self.source, self.v_depay, self.v_parse, self.v_decode, self.v_conv, self.v_sink]
        for el in elements:
            if el is None:
                print(f"[{name}] ERROR: Missing a required GStreamer element. Check your installation.")
                continue
            self.pipeline.add(el)

        # Link Video Path
        self.v_depay.link(self.v_parse)
        self.v_parse.link(self.v_decode)
        self.v_decode.link(self.v_conv)
        self.v_conv.link(self.v_sink)

        self.source.connect("pad-added", self.on_pad_added)

    def on_fps_measurement(self, sink, fps, droprate, avgfps):
        print(f"[{self.name}] Stats -> FPS: {fps:.1f} | Dropped: {droprate:.1f} | Avg: {avgfps:.1f}")

    def on_pad_added(self, src, new_pad):
        new_pad_caps = new_pad.get_current_caps()
        new_pad_struct = new_pad_caps.get_structure(0)
        media_type = new_pad_struct.get_string("media")

        if media_type == "video":
            sink_pad = self.v_depay.get_static_pad("sink")
            if not sink_pad.is_linked():
                new_pad.link(sink_pad)
                print(f"[{self.name}] Connected Video.")

    def start(self): self.pipeline.set_state(Gst.State.PLAYING)
    def stop(self): self.pipeline.set_state(Gst.State.NULL)

# --- Execution ---
Gst.init(None)
nvr_ip, admin, password, port = # Add here
channels = ["102", "402"]
urls = [f"rtsp://{admin}:{password}@{nvr_ip}:{port}/Streaming/Channels/{ch}" for ch in channels]

streams = [NVRStream(url, f"Cam_{i+1}") for i, url in enumerate(urls)]
for s in streams: s.start()

loop = GLib.MainLoop()
try:
    loop.run()
except KeyboardInterrupt:
    for s in streams: s.stop()