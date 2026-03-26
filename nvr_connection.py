import gi
import os
import sys
import argparse

gi.require_version('Gst', '1.0')
from gi.repository import Gst, GLib

class NVRStream:
    def __init__(self, nvr_ip, admin, password, port, channel, name):
        self.name = name
        self.pipeline = Gst.Pipeline.new(f"pipeline_{name}")

        # RTSP URL format: rtsp://<ip>:<port>/Streaming/Channels/<ch>
        # Note: We'll set credentials via rtspsrc properties for better reliability
        rtsp_url = f"rtsp://{nvr_ip}:{port}/Streaming/Channels/{channel}"
        
        # --- Source ---
        self.source = Gst.ElementFactory.make("rtspsrc", f"src_{name}")
        if not self.source:
            print(f"[{name}] ERROR: Failed to create rtspsrc.")
            return

        self.source.set_property("location", rtsp_url)
        self.source.set_property("user-id", admin)
        self.source.set_property("user-pw", password)
        self.source.set_property("latency", 200) # Buffer latency
        self.source.set_property("protocols", "tcp") # Forces TCP to avoid UDP issues

        # --- Decoding Pipeline ---
        self.v_depay = Gst.ElementFactory.make("rtph264depay", f"v_depay_{name}")
        self.v_parse = Gst.ElementFactory.make("h264parse", f"v_parse_{name}")
        
        # Try NVIDIA hardware decoder first, fallback to CPU
        self.v_decode = Gst.ElementFactory.make("nvh264dec", f"v_decode_{name}")
        if self.v_decode is None:
            print(f"[{name}] WARNING: nvh264dec not found. Using CPU decoder (avdec_h264).")
            self.v_decode = Gst.ElementFactory.make("avdec_h264", f"v_decode_{name}")
            
        self.v_conv = Gst.ElementFactory.make("videoconvert", f"v_conv_{name}")
        
        # --- Sink ---
        self.v_sink = Gst.ElementFactory.make("fpsdisplaysink", f"v_sink_{name}")
        self.v_sink.set_property("text-overlay", True)
        self.v_sink.set_property("sync", False)
        self.v_sink.set_property("signal-fps-measurements", True)
        self.v_sink.connect("fps-measurements", self.on_fps_measurement)
        
        inner_v_sink = Gst.ElementFactory.make("autovideosink", f"inner_v_sink_{name}")
        self.v_sink.set_property("video-sink", inner_v_sink)

        # Add and Link
        elements = [self.source, self.v_depay, self.v_parse, self.v_decode, self.v_conv, self.v_sink]
        for el in elements:
            if el is None:
                print(f"[{name}] ERROR: Missing a required GStreamer element ({el}).")
                return
            self.pipeline.add(el)

        # Link elements that don't depend on pads yet
        self.v_depay.link(self.v_parse)
        self.v_parse.link(self.v_decode)
        self.v_decode.link(self.v_conv)
        self.v_conv.link(self.v_sink)

        # RTSPSRC adds pads dynamically
        self.source.connect("pad-added", self.on_pad_added)

        # --- Bus Message Handling ---
        self.bus = self.pipeline.get_bus()
        self.bus.add_signal_watch()
        self.bus.connect("message", self.on_bus_message)

    def on_bus_message(self, bus, message):
        t = message.type
        if t == Gst.MessageType.ERROR:
            err, debug = message.parse_error()
            print(f"[{self.name}] ERROR: {err.message}")
            if "Unauthorized" in err.message or "401" in err.message:
                print(f"[{self.name}] !!! AUTHENTICATION FAILED !!! Check your admin/password.")
            # We don't necessarily want to kill everything if one cam fails, but we should inform.
            
        elif t == Gst.MessageType.WARNING:
            err, debug = message.parse_warning()
            print(f"[{self.name}] WARNING: {err.message}")
        elif t == Gst.MessageType.EOS:
            print(f"[{self.name}] End-Of-Stream reached.")

    def on_fps_measurement(self, sink, fps, droprate, avgfps):
        print(f"[{self.name}] Stats -> FPS: {fps:.1f} | Dropped: {droprate:.1f} | Avg: {avgfps:.1f}")

    def on_pad_added(self, src, new_pad):
        new_pad_caps = new_pad.get_current_caps()
        new_pad_struct = new_pad_caps.get_structure(0)
        media_type = new_pad_struct.get_string("media")

        if media_type == "video":
            sink_pad = self.v_depay.get_static_pad("sink")
            if not sink_pad.is_linked():
                ret = new_pad.link(sink_pad)
                if ret == Gst.PadLinkReturn.OK:
                    print(f"[{self.name}] Connected Video stream.")
                else:
                    print(f"[{self.name}] FAILED to connect Video stream.")

    def start(self): self.pipeline.set_state(Gst.State.PLAYING)
    def stop(self): self.pipeline.set_state(Gst.State.NULL)

def main():
    parser = argparse.ArgumentParser(description="NVR RTSP Connection Tool")
    parser.add_argument("--ip", help="NVR IP address")
    parser.add_argument("--user", help="NVR Username")
    parser.add_argument("--pwd", help="NVR Password")
    parser.add_argument("--port", type=int, default=554, help="RTSP Port")
    
    args = parser.parse_args()

    Gst.init(None)
    
    print(f"Connecting to {args.ip} as {args.user}...")
    
    streams = []
    channels= ["102", "202", "302", "402"]
    for i, ch in enumerate(channels):
        s = NVRStream(args.ip, args.user, args.pwd, args.port, ch, f"Cam_{i+1}")
        streams.append(s)
        s.start()

    loop = GLib.MainLoop()
    try:
        loop.run()
    except KeyboardInterrupt:
        print("\nStopping all streams...")
        for s in streams: s.stop()
    except Exception as e:
        print(f"Main loop error: {e}")

if __name__ == "__main__":
    main()