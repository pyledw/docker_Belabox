import os
import json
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

if __name__ == '__main__':
    # Running on 8081 to avoid conflict with Belabox
    app.run(host='0.0.0.0', port=8081)
