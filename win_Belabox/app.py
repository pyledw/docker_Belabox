import os
import subprocess
import signal
import time
import threading
import socket
import select
import shlex
from flask import Flask, request, jsonify, send_from_directory

# Ensure GStreamer is in PATH if installed in the default location
gst_bin_paths = [
    r"C:\gstreamer\1.0\msvc_x86_64\bin",
    r"C:\Program Files\gstreamer\1.0\msvc_x86_64\bin",
    r"C:\gstreamer\1.0\mingw_x86_64\bin",
    r"C:\Program Files\gstreamer\1.0\mingw_x86_64\bin",
    r"C:\gstreamer\1.0\x86_64\bin",
    r"C:\Program Files\gstreamer\1.0\x86_64\bin",
    r"C:\gstreamer\1.0\msvc_x86\bin",
    r"C:\Program Files (x86)\gstreamer\1.0\msvc_x86\bin",
    r"C:\gstreamer\1.0\mingw_x86\bin",
    r"C:\Program Files (x86)\gstreamer\1.0\mingw_x86\bin",
    r"C:\gstreamer\1.0\x86\bin",
    r"C:\Program Files (x86)\gstreamer\1.0\x86\bin"
]
for gst_bin_path in gst_bin_paths:
    if os.path.exists(gst_bin_path) and gst_bin_path not in os.environ.get('PATH', ''):
        os.environ['PATH'] = f"{gst_bin_path};{os.environ.get('PATH', '')}"

app = Flask(__name__, static_folder='static', static_url_path='')

# Configuration files
KEY_STORE = ".stream_keys"
SOURCE_STORE = ".stream_sources"
CONFIG_FILE = ".belabox_last_config"
UPLOAD_FOLDER = '.'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Globals
ffmpeg_process = None
ffmpeg_receiver_process = None
srtla_process = None
mediamtx_process = None
gstreamer_process = None

current_ffmpeg_cmd = None
current_ffmpeg_receiver_cmd = None
current_srtla_cmd = None
current_gstreamer_cmd = None
current_mode = None
intended_state = "stopped"

def log_watchdog(msg):
    t = time.strftime('%X')
    out = f"[{t}] Watchdog: {msg}"
    print(out)
    with open(os.path.join(os.getcwd(), 'logs', 'watchdog.log'), 'a') as f:
        f.write(out + "\n")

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
    global ffmpeg_process, ffmpeg_receiver_process, srtla_process, mediamtx_process, gstreamer_process
    global intended_state
    
    intended_state = "stopped"
    
    processes = [ffmpeg_process, ffmpeg_receiver_process, srtla_process, mediamtx_process, gstreamer_process]
    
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
    ffmpeg_receiver_process = None
    srtla_process = None
    mediamtx_process = None
    gstreamer_process = None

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
        
    ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''
    if ext in ['jpg', 'jpeg']:
        if os.path.exists(os.path.join(app.config['UPLOAD_FOLDER'], 'fallback.mp4')): 
            try: os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'fallback.mp4'))
            except: pass
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], 'fallback.jpg'))
    elif ext == 'mp4':
        if os.path.exists(os.path.join(app.config['UPLOAD_FOLDER'], 'fallback.jpg')): 
            try: os.remove(os.path.join(app.config['UPLOAD_FOLDER'], 'fallback.jpg'))
            except: pass
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], 'fallback.mp4'))
    else:
        return jsonify({"status": "error", "message": "Only JPG and MP4 are supported."}), 400
        
    return jsonify({"status": "success", "message": "Uploaded successfully"})

@app.route('/api/keys', methods=['POST'])
def add_key():
    data = request.json
    with open(KEY_STORE, 'a') as f:
        f.write(f"{data['name']}:{data['value']}\n")
    return jsonify({"status": "success"})

@app.route('/api/logs', methods=['GET'])
def get_logs():
    logs_data = {}
    
    logs_dir = os.path.join(os.getcwd(), 'logs')
    log_files = {
        "watchdog": os.path.join(logs_dir, "watchdog.log"),
        "ffmpeg": os.path.join(logs_dir, "ffmpeg_stats.log"),
        "ffmpeg_receiver": os.path.join(logs_dir, "ffmpeg_receiver_stats.log"),
        "gstreamer": os.path.join(logs_dir, "gstreamer_stats.log"),
        "srtla": os.path.join(logs_dir, "srtla_stats.log")
    }
    
    for key, path in log_files.items():
        if os.path.exists(path):
            try:
                with open(path, 'r', encoding='utf-8', errors='ignore') as f:
                    lines = f.readlines()
                    logs_data[key] = "".join(lines[-100:])
            except Exception as e:
                logs_data[key] = f"Error reading log: {e}"
        else:
            logs_data[key] = "Log file not found."
            
    return jsonify(logs_data)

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
    global current_ffmpeg_cmd, current_ffmpeg_receiver_cmd, current_srtla_cmd, current_gstreamer_cmd, current_mode, intended_state
    
    data = request.json
    mode = data.get('mode')
    current_mode = mode
    latency_us = int(data.get('latency', 2000)) * 1000
    disconnect_protection = data.get('disconnect_protection', False)
    
    # Read encoding settings
    video_codec = data.get('video_codec', 'copy')
    video_bitrate = data.get('video_bitrate', '')
    resolution = data.get('resolution', '')
    audio_bitrate = data.get('audio_bitrate', '')

    stop_processes()

    # Save last config
    with open(CONFIG_FILE, 'w') as f:
        f.write(f'LAST_MODE="{mode}"\n')
        f.write(f'LAST_VIDEO_CODEC="{video_codec}"\n')
        f.write(f'LAST_VIDEO_BITRATE="{video_bitrate}"\n')
        f.write(f'LAST_AUDIO_BITRATE="{audio_bitrate}"\n')
        f.write(f'LAST_RESOLUTION="{resolution}"\n')
        f.write(f'LAST_SRT_LATENCY="{data.get("latency", "2000")}"\n')
        f.write(f'LAST_DISCONNECT_PROTECTION="{"true" if disconnect_protection else "false"}"\n')

        if mode == 'FFMPEG':
            f.write(f'LAST_KEY_NAME="{data.get("key_name", "")}"\n')
            f.write(f'LAST_STREAM_KEY="{data.get("stream_key", "")}"\n')
        elif mode == 'OBS':
            f.write(f'LAST_OBS_TARGET="{data.get("obs_target", "")}"\n')
        elif mode == 'MULTI':
            f.write(f'LAST_MULTI_TARGETS="{data.get("multi_targets", "")}"\n')
            
    # Clear logs
    logs_dir = os.path.join(os.getcwd(), 'logs')
    with open(os.path.join(logs_dir, 'srtla_stats.log'), 'w') as f: f.write('')
    with open(os.path.join(logs_dir, 'ffmpeg_stats.log'), 'w') as f: f.write('')
    with open(os.path.join(logs_dir, 'ffmpeg_receiver_stats.log'), 'w') as f: f.write('')
    with open(os.path.join(logs_dir, 'gstreamer_stats.log'), 'w') as f: f.write('')
    with open(os.path.join(logs_dir, 'watchdog.log'), 'w') as f: f.write('')
    
    log_watchdog("User requested stream start.")

    # SRTLA command
    srtla_bin = os.path.join(os.getcwd(), 'bin', 'srtla_rec.exe')
    current_srtla_cmd = [srtla_bin, str(SRTLA_PORT), "127.0.0.1", str(LOCAL_SRT_PORT)]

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

    current_ffmpeg_receiver_cmd = None
    current_gstreamer_cmd = None
    
    # Finalize Target formatting
    if disconnect_protection:
        if mode != 'FFMPEG':
            stop_processes()
            return jsonify({"status": "error", "message": "Disconnect Protection is currently only supported in FFMPEG (YouTube) mode."}), 400
        
        stream_key = data.get('stream_key')
        OUTPUT_URL = f"{YOUTUBE_URL}/{stream_key}"
        INPUT_URL = "rtmp://127.0.0.1:1935/live/input"
        
        # TWO-STAGE PIPELINE
        # Receiver: Listen on SRT, dump directly to UDP pipe. This never gets a Broken Pipe from nginx, so it never loses SRT session!
        current_ffmpeg_receiver_cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-stats", 
                                       "-i", f"srt://127.0.0.1:{LOCAL_SRT_PORT}?mode=listener&latency={latency_us}",
                                       "-c", "copy", "-f", "mpegts", "udp://127.0.0.1:9999"]
        
        # Encoder: Read from UDP pipe, process, push to NGINX. Will die on idle, watchdog restarts it seamlessly.
        current_ffmpeg_cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-stats",
                              "-fflags", "+genpts", "-i", "udp://127.0.0.1:9999?fifo_size=500000&overrun_nonfatal=1"] + encode_settings
        current_ffmpeg_cmd += ["-f", "flv", INPUT_URL]
        
        VIDEO_CAPS = "video/x-raw,width=1920,height=1080,framerate=30/1,format=I420"
        AUDIO_CAPS = "audio/x-raw,rate=48000,channels=1,format=F32LE"
        BUFFER_NS = "3000000000"
        
        # Check if user uploaded an MP4 fallback
        fallback_name = "fallback.jpg"
        if os.path.exists(os.path.join(app.config['UPLOAD_FOLDER'], 'fallback.mp4')):
            fallback_name = "fallback.mp4"
            
        import pathlib
        fallback_path = os.path.abspath(os.path.join(app.config['UPLOAD_FOLDER'], fallback_name))
        fallback_uri = pathlib.Path(fallback_path).as_uri()
            
        import shutil
        gst_exe = None
        custom_path_file = "gstreamer_path.txt"
        
        # 1. Check custom override file
        if os.path.exists(custom_path_file):
            with open(custom_path_file, 'r') as f:
                custom_path = f.read().strip()
                if custom_path and os.path.exists(custom_path):
                    gst_exe = custom_path
                    
        # 2. Check PATH
        if not gst_exe:
            gst_exe = shutil.which("gst-launch-1.0.exe")
            
        # 3. Check default paths
        if not gst_exe:
            default_paths = [
                r"C:\gstreamer\1.0\msvc_x86_64\bin\gst-launch-1.0.exe",
                r"C:\Program Files\gstreamer\1.0\msvc_x86_64\bin\gst-launch-1.0.exe",
                r"C:\gstreamer\1.0\mingw_x86_64\bin\gst-launch-1.0.exe",
                r"C:\Program Files\gstreamer\1.0\mingw_x86_64\bin\gst-launch-1.0.exe",
                r"C:\gstreamer\1.0\x86_64\bin\gst-launch-1.0.exe",
                r"C:\Program Files\gstreamer\1.0\x86_64\bin\gst-launch-1.0.exe",
                r"C:\gstreamer\1.0\msvc_x86\bin\gst-launch-1.0.exe",
                r"C:\Program Files (x86)\gstreamer\1.0\msvc_x86\bin\gst-launch-1.0.exe",
                r"C:\gstreamer\1.0\mingw_x86\bin\gst-launch-1.0.exe",
                r"C:\Program Files (x86)\gstreamer\1.0\mingw_x86\bin\gst-launch-1.0.exe",
                r"C:\gstreamer\1.0\x86\bin\gst-launch-1.0.exe",
                r"C:\Program Files (x86)\gstreamer\1.0\x86\bin\gst-launch-1.0.exe"
            ]
            for dpath in default_paths:
                if os.path.exists(dpath):
                    gst_exe = dpath
                    break
                
        if not gst_exe or not os.path.exists(gst_exe):
            stop_processes()
            return jsonify({"status": "error", "message": "gst-launch-1.0 not found. Please create 'gstreamer_path.txt' in the folder and paste the full path to gst-launch-1.0.exe"}), 500
        gst_cmd_str = f'gst-launch-1.0 -e fallbacksrc name=fs uri={INPUT_URL} fallback-uri={fallback_uri} restart-on-eos=true flvmux name=mux streamable=true ! rtmpsink location="{OUTPUT_URL}" compositor name=vmix latency={BUFFER_NS} ! {VIDEO_CAPS} ! x264enc bitrate=8000 key-int-max=60 tune=zerolatency speed-preset=fast ! h264parse config-interval=1 ! queue ! mux.video audiomixer name=amix start-time-selection=0 latency={BUFFER_NS} ! {AUDIO_CAPS} ! audioconvert ! audioresample quality=10 resample-method=4 ! avenc_aac bitrate=320000 ! aacparse ! queue ! mux.audio fs.video_0 ! videoconvert ! videoscale ! videorate ! {VIDEO_CAPS} ! queue max-size-buffers=0 max-size-time={BUFFER_NS} leaky=downstream ! vmix. fs.audio_0 ! audioconvert ! audioresample ! audiorate skip-to-first=true ! {AUDIO_CAPS} ! queue max-size-buffers=0 max-size-time={BUFFER_NS} leaky=downstream ! amix.'
        current_gstreamer_cmd = shlex.split(gst_cmd_str)
        current_gstreamer_cmd[0] = gst_exe
    else:
        # SINGLE-STAGE PIPELINE
        current_ffmpeg_cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-stats", 
                              "-i", f"srt://127.0.0.1:{LOCAL_SRT_PORT}?mode=listener&latency={latency_us}"] + encode_settings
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

    intended_state = "starting"
    
    global ffmpeg_process, ffmpeg_receiver_process, srtla_process, gstreamer_process
    logs_dir = os.path.join(os.getcwd(), 'logs')
    
    if current_ffmpeg_receiver_cmd:
        log_watchdog("Starting FFMPEG Receiver...")
        ffmpeg_receiver_log = open(os.path.join(logs_dir, 'ffmpeg_receiver_stats.log'), 'w')
        try:
            ffmpeg_receiver_process = subprocess.Popen(current_ffmpeg_receiver_cmd, stdout=ffmpeg_receiver_log, stderr=ffmpeg_receiver_log)
        except Exception as e:
            intended_state = "stopped"
            stop_processes()
            return jsonify({"status": "error", "message": f"Error starting ffmpeg_receiver: {e}"}), 500

    log_watchdog("Starting FFMPEG Encoder...")
    ffmpeg_log = open(os.path.join(logs_dir, 'ffmpeg_stats.log'), 'w')
    try:
        ffmpeg_process = subprocess.Popen(current_ffmpeg_cmd, stdout=ffmpeg_log, stderr=ffmpeg_log)
    except FileNotFoundError:
        intended_state = "stopped"
        stop_processes()
        return jsonify({"status": "error", "message": "ffmpeg not found in PATH."}), 500

    time.sleep(1) # wait for listeners to bind
    
    log_watchdog("Starting SRTLA Proxy...")
    srtla_log = open(os.path.join(logs_dir, 'srtla_stats.log'), 'w')
    try:
        srtla_process = subprocess.Popen(current_srtla_cmd, stdout=srtla_log, stderr=srtla_log)
    except FileNotFoundError:
        intended_state = "stopped"
        stop_processes()
        return jsonify({"status": "error", "message": "srtla_rec binary not found in PATH."}), 500

    if current_gstreamer_cmd:
        log_watchdog("Starting GStreamer Fallback Pipeline...")
        gstreamer_log = open(os.path.join(logs_dir, 'gstreamer_stats.log'), 'w')
        try:
            gstreamer_process = subprocess.Popen(current_gstreamer_cmd, stdout=gstreamer_log, stderr=gstreamer_log)
        except FileNotFoundError:
            intended_state = "stopped"
            stop_processes()
            return jsonify({"status": "error", "message": "gst-launch-1.0 not found. Please create 'gstreamer_path.txt' in the folder and paste the full path to gst-launch-1.0.exe"}), 500
        
    intended_state = "running"
    return jsonify({"status": "success", "message": "Processes started"})

@app.route('/api/stop', methods=['POST'])
def stop_stream_api():
    stop_processes()
    return jsonify({"status": "success"})

@app.route('/api/status', methods=['GET'])
def get_status():
    global intended_state
    
    return jsonify({
        "running": intended_state == "running",
    })

def watchdog():
    global ffmpeg_process, ffmpeg_receiver_process, srtla_process, mediamtx_process, gstreamer_process
    logs_dir = os.path.join(os.getcwd(), 'logs')
    while True:
        time.sleep(2)
        if intended_state == "running":
            # Check MediaMTX
            if mediamtx_process is None or mediamtx_process.poll() is not None:
                try:
                    mediamtx_conf = os.path.join(os.getcwd(), 'mediamtx.yml')
                    mediamtx_bin = os.path.join(os.getcwd(), 'bin', 'mediamtx.exe')
                    if os.path.exists(mediamtx_bin):
                        mediamtx_process = subprocess.Popen([mediamtx_bin, mediamtx_conf], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception as e:
                    pass

            # Check FFMPEG Receiver (SRT)
            receiver_dead = False
            if current_ffmpeg_receiver_cmd:
                if ffmpeg_receiver_process is None or ffmpeg_receiver_process.poll() is not None:
                    log_watchdog("FFMPEG Receiver process exited.")
                    receiver_dead = True
                # Intentionally NOT using hung detection on receiver so it can wait indefinitely for Bond Bunny

            # Check SRTLA Proxy
            srtla_dead = False
            if current_srtla_cmd:
                if srtla_process is None or srtla_process.poll() is not None:
                    log_watchdog("SRTLA Proxy process exited.")
                    srtla_dead = True
            
            # Restart Receiver & Proxy together if one fails
            if receiver_dead or srtla_dead:
                log_watchdog("Restarting SRTLA and FFMPEG Receiver to recover SRT session...")
                if srtla_process and srtla_process.poll() is None:
                    try: srtla_process.kill()
                    except: pass
                if ffmpeg_receiver_process and ffmpeg_receiver_process.poll() is None:
                    try: ffmpeg_receiver_process.kill()
                    except: pass
                
                time.sleep(1) # Backoff
                
                if current_ffmpeg_receiver_cmd:
                    log_watchdog("Starting FFMPEG Receiver...")
                    ffmpeg_receiver_log = open(os.path.join(logs_dir, 'ffmpeg_receiver_stats.log'), 'w')
                    try: ffmpeg_receiver_process = subprocess.Popen(current_ffmpeg_receiver_cmd, stdout=ffmpeg_receiver_log, stderr=ffmpeg_receiver_log)
                    except Exception as e: log_watchdog(f"Error restarting receiver: {e}")

                time.sleep(1) # wait for bind
                
                if current_srtla_cmd:
                    log_watchdog("Starting SRTLA...")
                    srtla_log = open(os.path.join(logs_dir, 'srtla_stats.log'), 'w')
                    try: srtla_process = subprocess.Popen(current_srtla_cmd, stdout=srtla_log, stderr=srtla_log)
                    except Exception as e: log_watchdog(f"Error restarting srtla: {e}")

            # Check FFMPEG Encoder (Nginx publisher)
            if current_ffmpeg_cmd:
                encoder_dead = False
                if ffmpeg_process is None or ffmpeg_process.poll() is not None:
                    log_watchdog("FFMPEG Encoder process exited. (Likely idle drop)")
                    encoder_dead = True
                
                if encoder_dead:
                    log_watchdog("Restarting FFMPEG Encoder...")
                    time.sleep(1) # Backoff
                    ffmpeg_log = open(os.path.join(logs_dir, 'ffmpeg_stats.log'), 'w')
                    try: ffmpeg_process = subprocess.Popen(current_ffmpeg_cmd, stdout=ffmpeg_log, stderr=ffmpeg_log)
                    except Exception as e: log_watchdog(f"Error restarting encoder: {e}")

            # Check GStreamer
            if current_gstreamer_cmd and (gstreamer_process is None or gstreamer_process.poll() is not None):
                log_watchdog("GStreamer exited. Restarting...")
                time.sleep(1) # Backoff
                gstreamer_log = open(os.path.join(logs_dir, 'gstreamer_stats.log'), 'w')
                try: gstreamer_process = subprocess.Popen(current_gstreamer_cmd, stdout=gstreamer_log, stderr=gstreamer_log)
                except Exception as e: log_watchdog(f"Error restarting gstreamer: {e}")
        time.sleep(2)

threading.Thread(target=watchdog, daemon=True).start()

if __name__ == '__main__':
    port = 8080
    if os.path.exists('.web_port'):
        with open('.web_port', 'r') as f:
            try: port = int(f.read().strip())
            except: pass
    app.run(host='0.0.0.0', port=port)
