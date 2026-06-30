import os
import subprocess
import signal
import time
import threading
import socket
import select
import shlex
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder='static', static_url_path='')

# Configuration files
KEY_STORE = ".stream_keys"
SOURCE_STORE = ".stream_sources"
CONFIG_FILE = ".belabox_last_config"
UPLOAD_FOLDER = '.'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Process management
srtla_process = None
ffmpeg_process = None
nginx_process = None
gstreamer_process = None

current_srtla_cmd = None
current_ffmpeg_cmd = None
current_gstreamer_cmd = None

intended_state = "stopped"

# Network Constants
SRTLA_PORT = 5000
LOCAL_SRT_PORT = 6000
YOUTUBE_URL = "rtmp://a.rtmp.youtube.com/live2"

def ensure_files():
    for f in [KEY_STORE, SOURCE_STORE]:
        if not os.path.exists(f):
            open(f, 'w').close()
            
ensure_files()

def stop_processes():
    global srtla_process, ffmpeg_process, nginx_process, gstreamer_process
    global intended_state
    intended_state = "stopped"
    
    processes = [ffmpeg_process, srtla_process, nginx_process, gstreamer_process]
    
    for p in processes:
        if p:
            print(f"[{time.strftime('%X')}] Stopping process {p.pid}")
            try:
                p.send_signal(signal.SIGINT)
                p.wait(timeout=3)
            except:
                try: p.kill()
                except: pass
                
    ffmpeg_process = None
    srtla_process = None
    nginx_process = None
    gstreamer_process = None
        
    print(f"[{time.strftime('%X')}] Running extra cleanup (pkill)...")
    # Extra cleanup
    subprocess.run(["pkill", "-9", "-f", "srtla_rec"], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-9", "-f", "ffmpeg"], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-9", "-f", "gst-launch-1.0"], stderr=subprocess.DEVNULL)

@app.route('/')
def index():
    return app.send_static_file('index.html')

@app.route('/api/config', methods=['GET'])
def get_config():
    keys = []
    if os.path.exists(KEY_STORE):
        with open(KEY_STORE, 'r') as f:
            for line in f:
                if ':' in line:
                    name, val = line.strip().split(':', 1)
                    keys.append({"name": name, "value": val})
                    
    sources = []
    if os.path.exists(SOURCE_STORE):
        with open(SOURCE_STORE, 'r') as f:
            for line in f:
                if ':' in line:
                    name, val = line.strip().split(':', 1)
                    sources.append({"name": name, "value": val})
                    
    last_config = {}
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, 'r') as f:
            for line in f:
                if '=' in line:
                    k, v = line.strip().split('=', 1)
                    last_config[k] = v.strip('"')

    return jsonify({
        "keys": keys,
        "sources": sources,
        "last_config": last_config
    })

@app.route('/api/upload_fallback', methods=['POST'])
def upload_fallback():
    if 'file' not in request.files:
        return jsonify({"status": "error", "message": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"status": "error", "message": "No selected file"}), 400
    if file:
        ext = os.path.splitext(file.filename)[1].lower()
        if ext not in ['.jpg', '.jpeg']:
            return jsonify({"status": "error", "message": "Only JPEG images are supported for stability"}), 400
        
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], 'fallback.jpg'))
        return jsonify({"status": "success"})

@app.route('/api/keys', methods=['POST'])
def add_key():
    data = request.json
    with open(KEY_STORE, 'a') as f:
        f.write(f"{data['name']}:{data['value']}\n")
    return jsonify({"status": "success"})

@app.route('/api/keys/<name>', methods=['DELETE'])
def delete_key(name):
    lines = []
    if os.path.exists(KEY_STORE):
        with open(KEY_STORE, 'r') as f:
            lines = f.readlines()
    with open(KEY_STORE, 'w') as f:
        for line in lines:
            if not line.startswith(f"{name}:"):
                f.write(line)
    return jsonify({"status": "success"})

@app.route('/api/sources', methods=['POST'])
def add_source():
    data = request.json
    with open(SOURCE_STORE, 'a') as f:
        f.write(f"{data['name']}:{data['value']}\n")
    return jsonify({"status": "success"})

@app.route('/api/sources/<name>', methods=['DELETE'])
def delete_source(name):
    lines = []
    if os.path.exists(SOURCE_STORE):
        with open(SOURCE_STORE, 'r') as f:
            lines = f.readlines()
    with open(SOURCE_STORE, 'w') as f:
        for line in lines:
            if not line.startswith(f"{name}:"):
                f.write(line)
    return jsonify({"status": "success"})

@app.route('/api/start', methods=['POST'])
def start_stream():
    global srtla_process, ffmpeg_process, nginx_process, gstreamer_process
    global current_srtla_cmd, current_ffmpeg_cmd, current_gstreamer_cmd
    global intended_state
    
    data = request.json
    mode = data.get('mode')
    
    video_codec = data.get('video_codec', 'copy')
    video_bitrate = data.get('video_bitrate', '')
    audio_bitrate = data.get('audio_bitrate', '')
    resolution = data.get('resolution', '')
    srt_latency = data.get('srt_latency', '2000')
    disconnect_protection = data.get('disconnect_protection', False)

    try:
        latency_us = int(srt_latency) * 1000
    except:
        latency_us = 2000000
    
    stop_processes()
    
    # Save last config
    with open(CONFIG_FILE, 'w') as f:
        f.write(f'LAST_MODE="{mode}"\n')
        f.write(f'LAST_VIDEO_CODEC="{video_codec}"\n')
        f.write(f'LAST_VIDEO_BITRATE="{video_bitrate}"\n')
        f.write(f'LAST_AUDIO_BITRATE="{audio_bitrate}"\n')
        f.write(f'LAST_RESOLUTION="{resolution}"\n')
        f.write(f'LAST_SRT_LATENCY="{srt_latency}"\n')
        f.write(f'LAST_DISCONNECT_PROTECTION="{"true" if disconnect_protection else "false"}"\n')

        if mode == 'FFMPEG':
            f.write(f'LAST_KEY_NAME="{data.get("key_name", "")}"\n')
            f.write(f'LAST_STREAM_KEY="{data.get("stream_key", "")}"\n')
        elif mode == 'OBS':
            f.write(f'LAST_OBS_TARGET="{data.get("obs_target", "")}"\n')
        elif mode == 'MULTI':
            f.write(f'LAST_MULTI_TARGETS="{data.get("multi_targets", "")}"\n')
            
    # Clear logs
    with open('/tmp/srtla_stats.log', 'w') as f: f.write('')
    with open('/tmp/ffmpeg_stats.log', 'w') as f: f.write('')
    with open('/tmp/gstreamer_stats.log', 'w') as f: f.write('')

    # SRTLA command
    current_srtla_cmd = ["srtla_rec", str(SRTLA_PORT), "127.0.0.1", str(LOCAL_SRT_PORT)]

    # Build standard encode settings (used if protection is OFF)
    encode_settings = []
    if video_codec != 'copy':
        encode_settings += ["-c:v", video_codec]
        if video_bitrate:
            try:
                numeric_br = int(''.join(filter(str.isdigit, video_bitrate)))
                bufsize = f"{numeric_br * 2}k"
            except:
                bufsize = "4000k"
            encode_settings += ["-b:v", video_bitrate, "-maxrate", video_bitrate, "-bufsize", bufsize]
        if resolution:
            encode_settings += ["-vf", f"scale={resolution}"]
        
        encode_settings += ["-c:a", "aac"]
        if audio_bitrate:
            encode_settings += ["-b:a", audio_bitrate]
        if video_codec == 'libx264':
            encode_settings += ["-preset", "veryfast", "-g", "60"]
    else:
        encode_settings += ["-c", "copy"]

    ffmpeg_base = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-stats", 
                   "-i", f"srt://127.0.0.1:{LOCAL_SRT_PORT}?mode=listener&latency={latency_us}"]
    current_ffmpeg_cmd = ffmpeg_base + encode_settings
    current_gstreamer_cmd = None
    
    # Finalize Target formatting
    if disconnect_protection:
        if mode != 'FFMPEG':
            stop_processes()
            return jsonify({"status": "error", "message": "Disconnect Protection is currently only supported in FFMPEG (YouTube) mode."}), 400
        
        stream_key = data.get('stream_key')
        OUTPUT_URL = f"{YOUTUBE_URL}/{stream_key}"
        INPUT_URL = "rtmp://127.0.0.1:1935/live/input"
        
        current_ffmpeg_cmd += ["-f", "flv", INPUT_URL]
        
        VIDEO_CAPS = "video/x-raw,width=1920,height=1080,framerate=30/1,format=I420"
        AUDIO_CAPS = "audio/x-raw,rate=48000,channels=1,format=F32LE"
        BUFFER_NS = "3000000000"
        
        gst_cmd_str = f'gst-launch-1.0 -e fallbacksrc name=fs uri={INPUT_URL} fallback-uri=file:///app/fallback.jpg restart-on-eos=true flvmux name=mux streamable=true ! rtmpsink location="{OUTPUT_URL}" compositor name=vmix latency={BUFFER_NS} ! {VIDEO_CAPS} ! x264enc bitrate=8000 key-int-max=60 tune=zerolatency speed-preset=fast ! h264parse config-interval=1 ! queue ! mux.video audiomixer name=amix start-time-selection=0 latency={BUFFER_NS} ! {AUDIO_CAPS} ! audioconvert ! audioresample quality=10 resample-method=4 ! avenc_aac bitrate=320000 ! aacparse ! queue ! mux.audio fs.video_0 ! videoconvert ! videoscale ! videorate ! {VIDEO_CAPS} ! queue max-size-buffers=0 max-size-time={BUFFER_NS} leaky=downstream ! vmix. fs.audio_0 ! audioconvert ! audioresample ! audiorate skip-to-first=true ! {AUDIO_CAPS} ! queue max-size-buffers=0 max-size-time={BUFFER_NS} leaky=downstream ! amix.'
        current_gstreamer_cmd = shlex.split(gst_cmd_str)
    else:
        if mode == 'FFMPEG':
            stream_key = data.get('stream_key')
            current_ffmpeg_cmd += ["-f", "flv", f"{YOUTUBE_URL}/{stream_key}"]
        elif mode == 'OBS':
            relay_port = data.get('obs_target', '7000')
            current_ffmpeg_cmd += ["-f", "mpegts", f"srt://0.0.0.0:{relay_port}?mode=listener&latency={latency_us}"]
        elif mode == 'MULTI':
            targets = data.get('multi_targets', '').split('|')
            for t in targets:
                if t:
                    current_ffmpeg_cmd += ["-f", "flv", t]
        else:
            stop_processes()
            return jsonify({"status": "error", "message": "Invalid mode"}), 400

    intended_state = "running"
    
    print(f"[{time.strftime('%X')}] Starting FFMPEG...")
    ffmpeg_log = open('/tmp/ffmpeg_stats.log', 'w')
    try:
        ffmpeg_process = subprocess.Popen(current_ffmpeg_cmd, stdout=ffmpeg_log, stderr=ffmpeg_log)
    except FileNotFoundError:
        intended_state = "stopped"
        stop_processes()
        return jsonify({"status": "error", "message": "ffmpeg not found in PATH."}), 500

    time.sleep(1) # wait for ffmpeg to bind listener
    
    print(f"[{time.strftime('%X')}] Starting SRTLA...")
    srtla_log = open('/tmp/srtla_stats.log', 'w')
    try:
        srtla_process = subprocess.Popen(current_srtla_cmd, stdout=srtla_log, stderr=srtla_log)
    except FileNotFoundError:
        intended_state = "stopped"
        stop_processes()
        return jsonify({"status": "error", "message": "srtla_rec binary not found in PATH."}), 500

    if current_gstreamer_cmd:
        print(f"[{time.strftime('%X')}] Starting GStreamer Fallback Pipeline...")
        gstreamer_log = open('/tmp/gstreamer_stats.log', 'w')
        try:
            gstreamer_process = subprocess.Popen(current_gstreamer_cmd, stdout=gstreamer_log, stderr=gstreamer_log)
        except FileNotFoundError:
            intended_state = "stopped"
            stop_processes()
            return jsonify({"status": "error", "message": "gst-launch-1.0 not found in PATH."}), 500
        
    return jsonify({"status": "success", "message": "Processes started"})

@app.route('/api/stop', methods=['POST'])
def stop_stream_api():
    stop_processes()
    return jsonify({"status": "success"})

@app.route('/api/status', methods=['GET'])
def get_status():
    global srtla_process, ffmpeg_process
    
    is_running = False
    if srtla_process and srtla_process.poll() is None:
        is_running = True
        
    srtla_log = "Waiting for data..."
    if os.path.exists('/tmp/srtla_stats.log'):
        try:
            with open('/tmp/srtla_stats.log', 'r') as f:
                lines = f.readlines()[-25:]
                if lines: srtla_log = "".join(lines)
        except: pass
        
    ffmpeg_log = "Waiting for data..."
    if os.path.exists('/tmp/ffmpeg_stats.log'):
        try:
            with open('/tmp/ffmpeg_stats.log', 'r') as f:
                content = f.read().replace('\r', '\n')
                lines = content.splitlines(True)[-50:] # Capture last 50 lines for debugging
                if lines: ffmpeg_log = "".join(lines)
        except: pass

    gstreamer_log = "Waiting for data..."
    if os.path.exists('/tmp/gstreamer_stats.log'):
        try:
            with open('/tmp/gstreamer_stats.log', 'r') as f:
                lines = f.readlines()[-25:]
                if lines: gstreamer_log = "".join(lines)
        except: pass
        
    return jsonify({
        "running": is_running,
        "srtla_log": srtla_log,
        "ffmpeg_log": ffmpeg_log,
        "gstreamer_log": gstreamer_log
    })

def watchdog():
    global srtla_process, ffmpeg_process, nginx_process
    while True:
        if intended_state == "running":
            # Check NGINX
            if nginx_process is None or nginx_process.poll() is not None:
                try:
                    nginx_conf_path = os.path.abspath('nginx.conf')
                    nginx_process = subprocess.Popen(["nginx", "-c", nginx_conf_path, "-g", "daemon off;"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception as e:
                    pass

            # Check FFMPEG or SRTLA
            ffmpeg_dead = False
            if current_ffmpeg_cmd:
                if ffmpeg_process is None or ffmpeg_process.poll() is not None:
                    print(f"[{time.strftime('%X')}] Watchdog: FFMPEG process exited.")
                    ffmpeg_dead = True
                else:
                    # Detect hung ffmpeg that hasn't written stats in 5s but was previously streaming
                    try:
                        mtime = os.path.getmtime('/tmp/ffmpeg_stats.log')
                        if time.time() - mtime > 5:
                            with open('/tmp/ffmpeg_stats.log', 'r') as f:
                                f.seek(0, 2)
                                size = f.tell()
                                f.seek(max(0, size - 1000))
                                tail = f.read()
                                if 'frame=' in tail or 'size=' in tail:
                                    print(f"[{time.strftime('%X')}] Watchdog: FFMPEG hung detected (no stats for 5s)! Killing...")
                                    ffmpeg_dead = True
                    except:
                        pass

            srtla_dead = current_srtla_cmd and (srtla_process is None or srtla_process.poll() is not None)
            if srtla_dead:
                print(f"[{time.strftime('%X')}] Watchdog: SRTLA process exited.")
            
            if ffmpeg_dead or srtla_dead:
                print(f"[{time.strftime('%X')}] Watchdog: Restarting FFMPEG and SRTLA to ensure clean state...")
                # If one is dead, we restart both to ensure clean state
                if srtla_process and srtla_process.poll() is None:
                    try: srtla_process.kill()
                    except: pass
                if ffmpeg_process and ffmpeg_process.poll() is None:
                    try: ffmpeg_process.kill()
                    except: pass
                
                subprocess.run(["pkill", "-9", "-f", "srtla_rec"], stderr=subprocess.DEVNULL)
                subprocess.run(["pkill", "-9", "-f", "ffmpeg"], stderr=subprocess.DEVNULL)
                
                time.sleep(1) # Backoff
                
                if current_ffmpeg_cmd:
                    print(f"[{time.strftime('%X')}] Watchdog: Starting FFMPEG...")
                    ffmpeg_log = open('/tmp/ffmpeg_stats.log', 'w')
                    try: ffmpeg_process = subprocess.Popen(current_ffmpeg_cmd, stdout=ffmpeg_log, stderr=ffmpeg_log)
                    except Exception as e: print(f"[{time.strftime('%X')}] Error restarting ffmpeg:", e)

                time.sleep(1) # wait for ffmpeg to bind
                
                if current_srtla_cmd:
                    print(f"[{time.strftime('%X')}] Watchdog: Starting SRTLA...")
                    srtla_log = open('/tmp/srtla_stats.log', 'w')
                    try: srtla_process = subprocess.Popen(current_srtla_cmd, stdout=srtla_log, stderr=srtla_log)
                    except Exception as e: print(f"[{time.strftime('%X')}] Error restarting srtla:", e)
                    
            # Check GStreamer
            if current_gstreamer_cmd and (gstreamer_process is None or gstreamer_process.poll() is not None):
                print(f"[{time.strftime('%X')}] Watchdog: GStreamer exited. Restarting...")
                time.sleep(1) # Backoff
                gstreamer_log = open('/tmp/gstreamer_stats.log', 'w')
                try:
                    gstreamer_process = subprocess.Popen(current_gstreamer_cmd, stdout=gstreamer_log, stderr=gstreamer_log)
                except Exception as e:
                    print("Error restarting gstreamer:", e)
        time.sleep(2)

threading.Thread(target=watchdog, daemon=True).start()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
