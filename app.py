import os
import subprocess
import signal
import time
import threading
import socket
import select
import queue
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
nginx_process = None
stream_manager = None

current_srtla_cmd = None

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

class FfmpegProcess:
    def __init__(self, cmd, log_file=None):
        self.cmd = cmd
        self.log_file = log_file
        self.process = subprocess.Popen(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL)
        self.q = queue.Queue()
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.start()
        
    def _reader(self):
        for line in iter(self.process.stderr.readline, b''):
            decoded = line.decode('utf-8', errors='ignore')
            if self.log_file:
                with open(self.log_file, "a") as f:
                    f.write(decoded)
                    f.flush()
            self.q.put(decoded)
                
    def check_time_advanced(self):
        advanced = False
        while not self.q.empty():
            line = self.q.get_nowait()
            if "time=" in line:
                advanced = True
        return advanced
        
    def kill(self):
        if self.process and self.process.poll() is None:
            self.process.kill()
            self.process.wait()

class StreamManager(threading.Thread):
    def __init__(self, main_cmd, black_cmd, probe_cmd):
        super().__init__()
        self.daemon = True
        self.running = True
        self.state = "WAITING"
        self.main_cmd = main_cmd
        self.black_cmd = black_cmd
        self.probe_cmd = probe_cmd
        
        self.probe_process = None
        self.main_process = None
        self.black_process = None
        
        self.last_data_time = time.time()
        
    def kill_all(self):
        if self.probe_process: self.probe_process.kill()
        if self.main_process: self.main_process.kill()
        if self.black_process: self.black_process.kill()
        self.probe_process = None
        self.main_process = None
        self.black_process = None
        
    def stop(self):
        self.running = False
        self.kill_all()
        
    def run(self):
        self.probe_process = FfmpegProcess(self.probe_cmd)
        
        while self.running:
            if self.state == "WAITING":
                if self.probe_process and self.probe_process.check_time_advanced():
                    self.kill_all()
                    self.main_process = FfmpegProcess(self.main_cmd, '/tmp/ffmpeg_stats.log')
                    self.last_data_time = time.time()
                    self.state = "LIVE"
                    
            elif self.state == "LIVE":
                if self.main_process and self.main_process.check_time_advanced():
                    self.last_data_time = time.time()
                    
                if time.time() - self.last_data_time > 10.0:
                    self.kill_all()
                    self.black_process = FfmpegProcess(self.black_cmd, '/tmp/ffmpeg_stats.log')
                    self.probe_process = FfmpegProcess(self.probe_cmd)
                    self.state = "BLACK"
                    
                elif self.main_process and self.main_process.process.poll() is not None:
                     self.main_process = FfmpegProcess(self.main_cmd, '/tmp/ffmpeg_stats.log')
                     self.last_data_time = time.time()
                    
            elif self.state == "BLACK":
                if self.probe_process and self.probe_process.check_time_advanced():
                    self.kill_all()
                    self.main_process = FfmpegProcess(self.main_cmd, '/tmp/ffmpeg_stats.log')
                    self.last_data_time = time.time()
                    self.state = "LIVE"
                    
            time.sleep(0.5)

def stop_processes():
    global srtla_process, nginx_process, stream_manager
    global intended_state
    intended_state = "stopped"
    
    if stream_manager:
        stream_manager.stop()
        stream_manager = None
    
    processes = [srtla_process, nginx_process]
    
    for p in processes:
        if p:
            try:
                p.send_signal(signal.SIGINT)
                p.wait(timeout=3)
            except:
                try: p.kill()
                except: pass
                
    srtla_process = None
    nginx_process = None
        
    # Extra cleanup
    subprocess.run(["pkill", "-9", "-f", "srtla_rec"], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-9", "-f", "ffmpeg"], stderr=subprocess.DEVNULL)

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
    global srtla_process, ffmpeg_process, nginx_process
    global current_srtla_cmd, current_ffmpeg_cmd
    global intended_state
    
    data = request.json
    mode = data.get('mode')
    
    video_codec = data.get('video_codec', 'copy')
    video_bitrate = data.get('video_bitrate', '')
    audio_bitrate = data.get('audio_bitrate', '')
    resolution = data.get('resolution', '')
    srt_latency = data.get('srt_latency', '2000')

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
                   "-i", f"srt://127.0.0.1:{LOCAL_SRT_PORT}?mode=listener&latency={latency_us}&timeout=2000000"]
    targets = []
    if mode == 'FFMPEG':
        stream_key = data.get('stream_key')
        targets += ["-f", "flv", f"{YOUTUBE_URL}/{stream_key}"]
    elif mode == 'OBS':
        relay_port = data.get('obs_target', '7000')
        targets += ["-f", "mpegts", f"srt://0.0.0.0:{relay_port}?mode=listener&latency={latency_us}"]
    elif mode == 'MULTI':
        tgt_list = data.get('multi_targets', '').split('|')
        for t in tgt_list:
            if t:
                targets += ["-f", "flv", t]
    else:
        stop_processes()
        return jsonify({"status": "error", "message": "Invalid mode"}), 400

    main_cmd = ffmpeg_base + encode_settings + targets
    
    black_cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-stats", "-re",
        "-f", "lavfi", "-i", "color=c=black:s=1920x1080:r=30",
        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
        "-c:v", "libx264", "-preset", "veryfast", "-b:v", "3000k", "-maxrate", "3000k", "-bufsize", "6000k", "-g", "60",
        "-c:a", "aac", "-b:a", "128k", "-ar", "48000"
    ] + targets
    
    probe_cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning", "-stats",
        "-i", f"srt://127.0.0.1:{LOCAL_SRT_PORT}?mode=listener&latency={latency_us}&timeout=2000000",
        "-f", "null", "-"
    ]
    
    intended_state = "running"
    
    srtla_log = open('/tmp/srtla_stats.log', 'a')
    try:
        srtla_process = subprocess.Popen(current_srtla_cmd, stdout=srtla_log, stderr=srtla_log)
    except FileNotFoundError:
        intended_state = "stopped"
        return jsonify({"status": "error", "message": "srtla_rec binary not found in PATH."}), 500

    time.sleep(1) # wait for srtla to bind
    
    global stream_manager
    stream_manager = StreamManager(main_cmd, black_cmd, probe_cmd)
    stream_manager.start()
        
    return jsonify({"status": "success", "message": "Processes started"})
    
@app.route('/api/stop', methods=['POST'])
def stop_stream_api():
    stop_processes()
    return jsonify({"status": "success"})

@app.route('/api/status', methods=['GET'])
def get_status():
    global srtla_process
    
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
        
    return jsonify({
        "running": is_running,
        "srtla_log": srtla_log,
        "ffmpeg_log": ffmpeg_log
    })

def watchdog():
    global srtla_process, nginx_process
    while True:
        if intended_state == "running":
            # Check NGINX
            if nginx_process is None or nginx_process.poll() is not None:
                try:
                    nginx_conf_path = os.path.abspath('nginx.conf')
                    nginx_process = subprocess.Popen(["nginx", "-c", nginx_conf_path, "-g", "daemon off;"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception as e:
                    pass

            # Check SRTLA
            if current_srtla_cmd and (srtla_process is None or srtla_process.poll() is not None):
                srtla_log = open('/tmp/srtla_stats.log', 'a')
                try:
                    srtla_process = subprocess.Popen(current_srtla_cmd, stdout=srtla_log, stderr=srtla_log)
                except Exception as e:
                    print("Error restarting srtla:", e)
                    
        time.sleep(2)

threading.Thread(target=watchdog, daemon=True).start()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
