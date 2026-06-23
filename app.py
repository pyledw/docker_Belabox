import os
import subprocess
import signal
import time
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder='static', static_url_path='')

# Configuration files
KEY_STORE = ".stream_keys"
SOURCE_STORE = ".stream_sources"
CONFIG_FILE = ".belabox_last_config"

# Process management
srtla_process = None
ffmpeg_process = None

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
    global srtla_process, ffmpeg_process
    
    if ffmpeg_process:
        try:
            ffmpeg_process.send_signal(signal.SIGINT)
            ffmpeg_process.wait(timeout=3)
        except:
            ffmpeg_process.kill()
        ffmpeg_process = None
        
    if srtla_process:
        try:
            srtla_process.terminate()
            srtla_process.wait(timeout=3)
        except:
            srtla_process.kill()
        srtla_process = None
        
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
    global srtla_process, ffmpeg_process
    data = request.json
    mode = data.get('mode')
    
    stop_processes()
    
    # Save last config
    with open(CONFIG_FILE, 'w') as f:
        f.write(f'LAST_MODE="{mode}"\n')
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

    # Start SRTLA
    srtla_cmd = ["srtla_rec", str(SRTLA_PORT), "127.0.0.1", str(LOCAL_SRT_PORT)]
    # In a real environment, we'd log this properly. We redirect to file for the frontend.
    srtla_log = open('/tmp/srtla_stats.log', 'a')
    try:
        srtla_process = subprocess.Popen(srtla_cmd, stdout=srtla_log, stderr=srtla_log)
    except FileNotFoundError:
        return jsonify({"status": "error", "message": "srtla_rec binary not found in PATH."}), 500

    time.sleep(1) # wait for srtla to bind

    # Start FFMPEG
    ffmpeg_log = open('/tmp/ffmpeg_stats.log', 'a')
    ffmpeg_base = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-stats", 
                   "-i", f"srt://127.0.0.1:{LOCAL_SRT_PORT}?mode=listener&latency=200000"]
                   
    if mode == 'FFMPEG':
        stream_key = data.get('stream_key')
        cmd = ffmpeg_base + ["-c", "copy", "-f", "flv", f"{YOUTUBE_URL}/{stream_key}"]
    elif mode == 'OBS':
        relay_port = data.get('obs_target', '7000')
        cmd = ffmpeg_base + ["-c", "copy", "-f", "mpegts", f"srt://0.0.0.0:{relay_port}?mode=listener&latency=200000"]
    elif mode == 'MULTI':
        targets = data.get('multi_targets', '').split('|')
        cmd = ffmpeg_base.copy()
        for t in targets:
            if t:
                cmd += ["-c", "copy", "-f", "flv", t]
    else:
        stop_processes()
        return jsonify({"status": "error", "message": "Invalid mode"}), 400

    try:
        ffmpeg_process = subprocess.Popen(cmd, stdout=ffmpeg_log, stderr=ffmpeg_log)
    except FileNotFoundError:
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
                lines = content.splitlines(True)[-10:]
                if lines: ffmpeg_log = "".join(lines)
        except: pass

    return jsonify({
        "running": is_running,
        "srtla_log": srtla_log,
        "ffmpeg_log": ffmpeg_log
    })

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
