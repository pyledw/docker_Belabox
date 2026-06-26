import os
import subprocess
import signal
import time
import threading
import socket
import select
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
ffmpeg_splash_process = None
ffmpeg_belabox_process = None
ffmpeg_black_process = None
nginx_process = None

current_srtla_cmd = None
current_ffmpeg_cmd = None
current_ffmpeg_splash_cmd = None
current_ffmpeg_belabox_cmd = None
current_ffmpeg_black_cmd = None

intended_state = "stopped"
stream_switcher = None

# Network Constants
SRTLA_PORT = 5000
LOCAL_SRT_PORT = 6000
YOUTUBE_URL = "rtmp://a.rtmp.youtube.com/live2"

def ensure_files():
    for f in [KEY_STORE, SOURCE_STORE]:
        if not os.path.exists(f):
            open(f, 'w').close()
            
ensure_files()

import collections

class StreamSwitcher(threading.Thread):
    def __init__(self):
        super().__init__()
        self.running = True
        self.active_scene = 'splash'
        self.v_size = 1920 * 1080 * 3 // 2
        self.a_size = 6400
        self.daemon = True
        
        self.frames = {
            'belabox_v': collections.deque(maxlen=1), 'belabox_a': collections.deque(maxlen=1),
            'splash_v': collections.deque(maxlen=1), 'splash_a': collections.deque(maxlen=1),
            'black_v': collections.deque(maxlen=1), 'black_a': collections.deque(maxlen=1)
        }
        
        # Approximate YUV black (Y=16, U=128, V=128)
        self.black_v = b'\x10' * (1920 * 1080) + b'\x80' * (1920 * 1080 // 2)
        self.black_a = b'\x00' * self.a_size
        
        self.servers = []
        self.start_server(20001, 'belabox_v', self.v_size)
        self.start_server(20002, 'belabox_a', self.a_size)
        self.start_server(20003, 'splash_v', self.v_size)
        self.start_server(20004, 'splash_a', self.a_size)
        self.start_server(20005, 'black_v', self.v_size)
        self.start_server(20006, 'black_a', self.a_size)
        
    def log(self, msg):
        with open("/tmp/switcher_debug.log", "a") as f:
            f.write(str(msg) + "\n")
        
    def start_server(self, port, name, chunk_size):
        def handler():
            sock = socket.socket()
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('127.0.0.1', port))
            sock.listen(1)
            sock.settimeout(1.0)
            while self.running:
                try:
                    conn, _ = sock.accept()
                    conn.settimeout(1.0)
                    buf = bytearray()
                    while self.running:
                        try:
                            data = conn.recv(chunk_size - len(buf))
                            if not data: break
                            buf.extend(data)
                            if len(buf) == chunk_size:
                                self.frames[name].append(bytes(buf))
                                buf = bytearray()
                        except socket.timeout:
                            pass
                except socket.timeout:
                    pass
                except Exception:
                    pass
            sock.close()
        t = threading.Thread(target=handler, daemon=True)
        t.start()
        self.servers.append(t)
        
    def set_scene(self, scene):
        if scene in ["belabox", "splash", "black"]:
            self.active_scene = scene
            
    def stop(self):
        self.running = False
        
    def run(self):
        while self.running:
            connected = False
            self.log("Waiting for ffmpeg_out to open TCP ports 20007 and 20008...")
            while self.running and not connected:
                out_v = socket.socket()
                out_a = socket.socket()
                try:
                    out_v.connect(('127.0.0.1', 20007))
                    out_v.sendall(self.black_v) # Prevent FFmpeg probe deadlock
                    time.sleep(0.2) # Give ffmpeg time to open the second socket
                    out_a.connect(('127.0.0.1', 20008))
                    out_a.sendall(self.black_a)
                    connected = True
                    self.log("Connected to ffmpeg_out successfully!")
                except:
                    out_v.close()
                    out_a.close()
                    time.sleep(0.5)
                    
            next_t = time.time() + 1/30.0
            frame_count = 0
            while self.running and connected:
                scene = self.active_scene
                
                q_v = self.frames[f'{scene}_v']
                v_frame = q_v[-1] if q_v else (self.frames['black_v'][-1] if self.frames['black_v'] else self.black_v)
                
                q_a = self.frames[f'{scene}_a']
                a_frame = q_a[-1] if q_a else (self.frames['black_a'][-1] if self.frames['black_a'] else self.black_a)
                
                try:
                    out_v.sendall(v_frame)
                    out_a.sendall(a_frame)
                    frame_count += 1
                    if frame_count % 150 == 0:
                        self.log(f"Sent 150 frames. Current scene: {scene}")
                except Exception as e:
                    self.log(f"ffmpeg_out connection dropped: {e}")
                    break
                    
                now = time.time()
                if next_t > now:
                    time.sleep(next_t - now)
                next_t += 1/30.0
                
            out_v.close()
            out_a.close()
            self.log("Disconnected, retrying...")

def stop_processes():
    global srtla_process, ffmpeg_process, ffmpeg_splash_process, ffmpeg_belabox_process, ffmpeg_black_process, nginx_process
    global intended_state, stream_switcher
    intended_state = "stopped"
    
    if stream_switcher:
        stream_switcher.stop()
        stream_switcher = None
    
    processes = [ffmpeg_process, ffmpeg_splash_process, ffmpeg_belabox_process, ffmpeg_black_process, srtla_process, nginx_process]
    
    for p in processes:
        if p:
            try:
                p.send_signal(signal.SIGINT)
                p.wait(timeout=3)
            except:
                try: p.kill()
                except: pass
                
    ffmpeg_process = None
    ffmpeg_splash_process = None
    ffmpeg_belabox_process = None
    ffmpeg_black_process = None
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

@app.route('/api/splash', methods=['POST'])
def upload_splash():
    if 'file' not in request.files:
        return jsonify({"status": "error", "message": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"status": "error", "message": "No selected file"}), 400
    if file:
        file.save(os.path.join(app.config['UPLOAD_FOLDER'], 'splash.jpg'))
        return jsonify({'status': 'success', 'message': 'Splash image uploaded'})

@app.route('/api/scene', methods=['POST'])
def set_scene():
    global stream_switcher
    data = request.json
    scene = data.get('scene')
    if not scene or scene not in ["belabox", "splash", "black"]:
        return jsonify({'status': 'error', 'message': 'Invalid scene'}), 400
        
    if stream_switcher:
        stream_switcher.set_scene(scene)
        return jsonify({'status': 'success', 'message': f'Switched to {scene}'})
    else:
        return jsonify({'status': 'error', 'message': 'Protection not active'}), 400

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
    global srtla_process, ffmpeg_process, ffmpeg_splash_process, ffmpeg_belabox_process, ffmpeg_black_process, nginx_process
    global current_srtla_cmd, current_ffmpeg_cmd, current_ffmpeg_splash_cmd, current_ffmpeg_belabox_cmd, current_ffmpeg_black_cmd
    global intended_state, stream_switcher
    
    data = request.json
    mode = data.get('mode')
    
    video_codec = data.get('video_codec', 'copy')
    video_bitrate = data.get('video_bitrate', '')
    audio_bitrate = data.get('audio_bitrate', '')
    resolution = data.get('resolution', '')
    srt_latency = data.get('srt_latency', '2000')
    protection_enabled = data.get('protection_enabled', False)
    protection_timeout = data.get('protection_timeout', '5')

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
        f.write(f'LAST_PROTECTION_ENABLED="{str(protection_enabled).lower()}"\n')
        f.write(f'LAST_PROTECTION_TIMEOUT="{protection_timeout}"\n')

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

    if protection_enabled:
        # We enforce strict 1920x1080 30fps for the raw pipe
        protected_res = "1920:1080"
        
        # 1. Splash Stream (Raw TCP 20003/20004)
        if os.path.exists("splash.jpg"):
            splash_input = ["-stream_loop", "-1", "-i", "splash.jpg"]
            splash_vf = f"scale={protected_res}:force_original_aspect_ratio=decrease,pad={protected_res}:(ow-iw)/2:(oh-ih)/2,fps=30"
        else:
            splash_input = ["-f", "lavfi", "-i", f"color=c=black:s={protected_res.replace(':', 'x')}:r=30"]
            splash_vf = f"fps=30"
        
        current_ffmpeg_splash_cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "warning", "-re"
        ] + splash_input + [
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-map", "0:v", "-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-vf", splash_vf, "-f", "rawvideo", "tcp://127.0.0.1:20003",
            "-map", "1:a", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", "-f", "s16le", "tcp://127.0.0.1:20004"
        ]
        
        # 2. Black Stream (Raw TCP 20005/20006)
        current_ffmpeg_black_cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "warning", "-re",
            "-f", "lavfi", "-i", f"color=c=black:s={protected_res.replace(':', 'x')}:r=30",
            "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
            "-map", "0:v", "-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-vf", "fps=30", "-f", "rawvideo", "tcp://127.0.0.1:20005",
            "-map", "1:a", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", "-f", "s16le", "tcp://127.0.0.1:20006"
        ]
        
        # 3. Belabox Stream (Raw TCP 20001/20002)
        current_ffmpeg_belabox_cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "warning",
            "-i", f"srt://127.0.0.1:{LOCAL_SRT_PORT}?mode=listener&latency={latency_us}&timeout=2000000",
            "-map", "0:v", "-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-vf", f"scale={protected_res},fps=30", "-f", "rawvideo", "tcp://127.0.0.1:20001",
            "-map", "0:a?", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", "-f", "s16le", "tcp://127.0.0.1:20002"
        ]
        
        # 4. Output Stream (Reads Raw TCP 20007/20008, Encodes to Target)
        ffmpeg_base = [
            "ffmpeg", "-hide_banner", "-loglevel", "verbose", "-stats",
            "-thread_queue_size", "1024", "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", "1920x1080", "-r", "30", "-i", "tcp://127.0.0.1:20007?listen=1",
            "-thread_queue_size", "1024", "-f", "s16le", "-ar", "48000", "-ac", "2", "-i", "tcp://127.0.0.1:20008?listen=1"
        ]
        prot_v_bitrate = video_bitrate if video_bitrate else "3000k"
        try: prot_bufsize = f"{int(''.join(filter(str.isdigit, prot_v_bitrate))) * 2}k"
        except: prot_bufsize = "6000k"
        
        encode_settings = [
            "-c:v", "libx264", "-preset", "veryfast",
            "-b:v", prot_v_bitrate, "-maxrate", prot_v_bitrate, "-bufsize", prot_bufsize,
            "-g", "60", "-c:a", "aac", "-b:a", audio_bitrate if audio_bitrate else "128k"
        ]
        current_ffmpeg_cmd = ffmpeg_base + encode_settings
        
        try:
            stream_switcher = StreamSwitcher()
            stream_switcher.start()
        except:
            pass
            
    else:
        current_ffmpeg_splash_cmd = None
        current_ffmpeg_belabox_cmd = None
        current_ffmpeg_black_cmd = None
        
        ffmpeg_base = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-stats", 
                       "-i", f"srt://127.0.0.1:{LOCAL_SRT_PORT}?mode=listener&latency={latency_us}&timeout=2000000"]
        current_ffmpeg_cmd = ffmpeg_base + encode_settings
        
    # Finalize Target formatting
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
    
    srtla_log = open('/tmp/srtla_stats.log', 'a')
    try:
        srtla_process = subprocess.Popen(current_srtla_cmd, stdout=srtla_log, stderr=srtla_log)
    except FileNotFoundError:
        intended_state = "stopped"
        return jsonify({"status": "error", "message": "srtla_rec binary not found in PATH."}), 500

    time.sleep(1) # wait for srtla to bind
    
    ffmpeg_log = open('/tmp/ffmpeg_stats.log', 'a')
    
    if protection_enabled:
        try:
            ffmpeg_splash_process = subprocess.Popen(current_ffmpeg_splash_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ffmpeg_belabox_process = subprocess.Popen(current_ffmpeg_belabox_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ffmpeg_black_process = subprocess.Popen(current_ffmpeg_black_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            intended_state = "stopped"
            stop_processes()
            return jsonify({"status": "error", "message": f"Failed starting protected inputs: {e}"}), 500

    try:
        ffmpeg_process = subprocess.Popen(current_ffmpeg_cmd, stdout=ffmpeg_log, stderr=ffmpeg_log)
    except FileNotFoundError:
        intended_state = "stopped"
        stop_processes()
        return jsonify({"status": "error", "message": "ffmpeg not found in PATH."}), 500
        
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
        
    # Append the python switcher debug logs to the ffmpeg log view so the user can see it in the UI!
    switcher_log = ""
    if os.path.exists('/tmp/switcher_debug.log'):
        try:
            with open('/tmp/switcher_debug.log', 'r') as f:
                lines = f.readlines()[-30:] # Capture last 30 lines
                if lines: switcher_log = "\n\n--- SWITCHER DEBUG LOGS ---\n" + "".join(lines)
        except: pass

    return jsonify({
        "running": is_running,
        "srtla_log": srtla_log,
        "ffmpeg_log": ffmpeg_log + switcher_log
    })

def watchdog():
    global srtla_process, ffmpeg_process, ffmpeg_splash_process, ffmpeg_belabox_process, ffmpeg_black_process, nginx_process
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
                    
            # Check Splash
            if current_ffmpeg_splash_cmd and (ffmpeg_splash_process is None or ffmpeg_splash_process.poll() is not None):
                try:
                    ffmpeg_splash_process = subprocess.Popen(current_ffmpeg_splash_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except: pass
                
            # Check Black
            if current_ffmpeg_black_cmd and (ffmpeg_black_process is None or ffmpeg_black_process.poll() is not None):
                try:
                    ffmpeg_black_process = subprocess.Popen(current_ffmpeg_black_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except: pass
                
            # Check Belabox
            if current_ffmpeg_belabox_cmd and (ffmpeg_belabox_process is None or ffmpeg_belabox_process.poll() is not None):
                try:
                    ffmpeg_belabox_process = subprocess.Popen(current_ffmpeg_belabox_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except: pass
            
            # Check FFMPEG
            if current_ffmpeg_cmd and (ffmpeg_process is None or ffmpeg_process.poll() is not None):
                time.sleep(1) # Backoff
                ffmpeg_log = open('/tmp/ffmpeg_stats.log', 'a')
                try:
                    ffmpeg_process = subprocess.Popen(current_ffmpeg_cmd, stdout=ffmpeg_log, stderr=ffmpeg_log)
                except Exception as e:
                    print("Error restarting ffmpeg:", e)
        time.sleep(2)

threading.Thread(target=watchdog, daemon=True).start()

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
