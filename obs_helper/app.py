import os
import json
import subprocess
import psutil
# pyrefly: ignore [missing-import]
import obsws_python as obs
from flask import Flask, request, jsonify, send_from_directory

app = Flask(__name__, static_folder='static', static_url_path='')

# Determine default OBS profile path based on OS
if os.name == 'nt':
    DEFAULT_BASE_PATH = os.path.join(os.environ.get('APPDATA', ''), 'obs-studio', 'basic', 'profiles')
else:
    DEFAULT_BASE_PATH = os.path.expanduser('~/.config/obs-studio/basic/profiles')

current_base_path = DEFAULT_BASE_PATH

@app.route('/')
def index():
    return app.send_static_file('index.html')

@app.route('/api/profiles', methods=['GET'])
def get_profiles():
    global current_base_path
    custom_path = request.args.get('path')
    if custom_path:
        current_base_path = custom_path

    profiles = []
    if os.path.exists(current_base_path):
        for entry in os.scandir(current_base_path):
            if entry.is_dir():
                # Check if it has basic.ini or service.json, typically indicates a profile
                if os.path.exists(os.path.join(entry.path, 'basic.ini')) or os.path.exists(os.path.join(entry.path, 'service.json')):
                    profiles.append(entry.name)
    
    return jsonify({
        "base_path": current_base_path,
        "profiles": profiles
    })

@app.route('/api/profile/<profile_name>/service', methods=['GET'])
def get_service(profile_name):
    service_path = os.path.join(current_base_path, profile_name, 'service.json')
    if not os.path.exists(service_path):
        return jsonify({"error": "service.json not found", "server": "", "key": ""}), 404
        
    try:
        with open(service_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
            
        settings = data.get('settings', {})
        return jsonify({
            "server": settings.get('server', ''),
            "key": settings.get('key', '')
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/profile/<profile_name>/service', methods=['POST'])
def update_service(profile_name):
    req_data = request.json
    service_path = os.path.join(current_base_path, profile_name, 'service.json')
    
    data = {"settings": {}, "type": "rtmp_custom"}
    
    if os.path.exists(service_path):
        try:
            with open(service_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            pass # Use generic template if corrupt
            
    if 'settings' not in data:
        data['settings'] = {}
        
    if 'server' in req_data:
        data['settings']['server'] = req_data['server']
    if 'key' in req_data:
        data['settings']['key'] = req_data['key']
        
    # Ensure directory exists
    os.makedirs(os.path.dirname(service_path), exist_ok=True)
        
    try:
        with open(service_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=4)
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/launch', methods=['POST'])
def launch_obs():
    # Prevent multiple instances
    for p in psutil.process_iter(['name']):
        if p.info['name'] and p.info['name'].lower() in ['obs64.exe', 'obs.exe', 'obs']:
            return jsonify({"error": "OBS is already running. Please close it first."}), 400

    req_data = request.json
    profile = req_data.get('profile', '')
    start_stream = req_data.get('start_stream', False)
    obs_path = req_data.get('obs_path', r'C:\Program Files\obs-studio\bin\64bit\obs64.exe')
    
    if not os.path.exists(obs_path):
        return jsonify({"error": f"OBS not found at {obs_path}"}), 404
        
    cmd = [obs_path]
    cmd.extend(["--disable-shutdown-check"]) # Prevents the Safe Mode prompt if previously force-killed
    
    if profile:
        cmd.extend(["--profile", profile])
    if start_stream:
        cmd.append("--startstreaming")
        
    try:
        obs_dir = os.path.dirname(obs_path)
        creationflags = 0
        if os.name == 'nt':
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(cmd, cwd=obs_dir, creationflags=creationflags)
        return jsonify({"status": "success", "message": "OBS launched successfully!"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/status', methods=['GET'])
def get_status():
    obs_running = False
    for p in psutil.process_iter(['name']):
        if p.info['name'] and p.info['name'].lower() in ['obs64.exe', 'obs.exe', 'obs']:
            obs_running = True
            break
            
    is_streaming = False
    current_scene = ""
    scenes = []
    if obs_running:
        ws_port = request.args.get('ws_port')
        ws_pass = request.args.get('ws_pass')
        if ws_port and ws_pass:
            try:
                cl = obs.ReqClient(host='localhost', port=int(ws_port), password=ws_pass, timeout=1)
                resp = cl.get_stream_status()
                is_streaming = resp.output_active
                
                resp_scenes = cl.get_scene_list()
                current_scene = resp_scenes.current_program_scene_name
                scenes = [s.get('sceneName') or s.get('scene_name') for s in resp_scenes.scenes]
            except:
                pass

    return jsonify({
        "obs_running": obs_running, 
        "is_streaming": is_streaming, 
        "current_scene": current_scene,
        "scenes": scenes
    })

@app.route('/api/terminate', methods=['POST'])
def terminate_obs():
    import time
    is_running = False
    
    for p in psutil.process_iter(['name']):
        if p.info['name'] and p.info['name'].lower() in ['obs64.exe', 'obs.exe', 'obs']:
            is_running = True
            break
            
    if not is_running:
        return jsonify({"status": "not_running"})
        
    if os.name == 'nt':
        # Graceful close request (sends WM_CLOSE) so OBS can save state
        subprocess.run(["taskkill", "/IM", "obs64.exe"], capture_output=True)
        time.sleep(1.5) # Wait for it to safely terminate
        
    # Force kill if it's still hanging
    for p in psutil.process_iter(['name']):
        if p.info['name'] and p.info['name'].lower() in ['obs64.exe', 'obs.exe', 'obs']:
            try:
                p.kill()
            except:
                pass
                
    return jsonify({"status": "success"})

@app.route('/api/stream_control', methods=['POST'])
def stream_control():
    req_data = request.json
    action = req_data.get('action') # 'start' or 'stop'
    ws_port = req_data.get('ws_port', 4455)
    ws_pass = req_data.get('ws_pass', '')
    
    try:
        cl = obs.ReqClient(host='localhost', port=int(ws_port), password=ws_pass, timeout=3)
        if action == 'start':
            cl.start_stream()
            return jsonify({"status": "success", "message": "Stream started"})
        elif action == 'stop':
            cl.stop_stream()
            return jsonify({"status": "success", "message": "Stream stopped"})
        else:
            return jsonify({"error": "Invalid action"}), 400
    except Exception as e:
        return jsonify({"error": "WebSocket Error: " + str(e)}), 500

@app.route('/api/scenes', methods=['POST'])
def change_scene():
    ws_port = request.json.get('ws_port')
    ws_pass = request.json.get('ws_pass')
    scene_name = request.json.get('scene_name')
    
    if not ws_port or not ws_pass or not scene_name:
        return jsonify({"error": "Missing parameters"}), 400
        
    try:
        cl = obs.ReqClient(host='localhost', port=int(ws_port), password=ws_pass, timeout=2)
        cl.set_current_program_scene(scene_name)
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route('/api/preview', methods=['GET'])
def get_preview():
    ws_port = request.args.get('ws_port')
    ws_pass = request.args.get('ws_pass')
    if not ws_port or not ws_pass:
        return jsonify({"error": "Missing credentials"}), 400
        
    try:
        cl = obs.ReqClient(host='localhost', port=int(ws_port), password=ws_pass, timeout=2)
        resp_scene = cl.get_current_program_scene()
        scene_name = resp_scene.current_program_scene_name
        
        # Request a highly compressed JPEG screenshot
        resp_img = cl.get_source_screenshot(
            scene_name,
            'jpeg',
            640,
            360,
            50
        )
        return jsonify({"image_data": resp_img.image_data})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    # Running on 8081 to avoid conflict with Belabox
    app.run(host='0.0.0.0', port=8081)
