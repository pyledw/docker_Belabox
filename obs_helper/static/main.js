document.addEventListener('DOMContentLoaded', () => {
    const basePathInput = document.getElementById('basePathInput');
    const setBasePathBtn = document.getElementById('setBasePathBtn');
    const profileSelect = document.getElementById('profileSelect');
    
    const editorContent = document.getElementById('editorContent');
    const noProfileMsg = document.getElementById('noProfileMsg');
    
    const serverInput = document.getElementById('serverInput');
    const keyInput = document.getElementById('keyInput');
    const saveBtn = document.getElementById('saveBtn');
    const statusText = document.querySelector('#globalStatus span');
    const globalStatus = document.getElementById('globalStatus');

    const obsPathInput = document.getElementById('obsPathInput');
    
    // Process Control Elements
    const obsStatusBadge = document.getElementById('obsStatusBadge');
    const obsStatusText = obsStatusBadge.querySelector('span');
    const launchControls = document.getElementById('launchControls');
    const runningControls = document.getElementById('runningControls');
    const launchObsBtn = document.getElementById('launchObsBtn');
    const wsPort = document.getElementById('wsPort');
    const wsPass = document.getElementById('wsPass');
    const startStreamBtn = document.getElementById('startStreamBtn');
    const stopStreamBtn = document.getElementById('stopStreamBtn');
    const closeObsBtn = document.getElementById('closeObsBtn');
    const sceneSelect = document.getElementById('sceneSelect');

    // Preview Elements
    const previewCard = document.getElementById('previewCard');
    const previewImage = document.getElementById('previewImage');
    const previewLoading = document.getElementById('previewLoading');
    let previewInterval = null;

    let currentProfile = '';
    let cachedScenes = [];

    // Initialize LocalStorage Credentials
    const savedPort = localStorage.getItem('obsWsPort');
    const savedPass = localStorage.getItem('obsWsPass');
    if (savedPort) wsPort.value = savedPort;
    if (savedPass) wsPass.value = savedPass;

    // Initialize
    fetchProfiles();
    pollStatus();
    setInterval(pollStatus, 3000);

    // Event Listeners
    wsPort.addEventListener('change', () => localStorage.setItem('obsWsPort', wsPort.value));
    wsPass.addEventListener('change', () => localStorage.setItem('obsWsPass', wsPass.value));

    sceneSelect.addEventListener('change', () => {
        const targetScene = sceneSelect.value;
        if (!targetScene) return;
        
        sceneSelect.disabled = true;
        fetch('/api/scenes', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                ws_port: wsPort.value,
                ws_pass: wsPass.value,
                scene_name: targetScene
            })
        })
        .then(res => res.json())
        .then(data => {
            sceneSelect.disabled = false;
            if (data.status === 'success') {
                showStatus('Switched to ' + targetScene, 'var(--success)');
                pollPreview(); // Immediately fetch the new preview frame
            } else {
                showStatus('Error switching scene', 'var(--accent)');
            }
        })
        .catch(() => {
            sceneSelect.disabled = false;
        });
    });

    setBasePathBtn.addEventListener('click', () => {
        fetchProfiles(basePathInput.value);
    });

    profileSelect.addEventListener('change', (e) => {
        currentProfile = e.target.value;
        if (currentProfile) {
            loadProfileService(currentProfile);
        } else {
            editorContent.classList.add('hidden');
            noProfileMsg.classList.remove('hidden');
        }
    });

    saveBtn.addEventListener('click', () => {
        if (!currentProfile) return;
        
        saveBtn.disabled = true;
        saveBtn.textContent = 'Saving...';
        
        fetch(`/api/profile/${encodeURIComponent(currentProfile)}/service`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                server: serverInput.value,
                key: keyInput.value
            })
        })
        .then(res => res.json())
        .then(data => {
            saveBtn.disabled = false;
            saveBtn.textContent = 'Save Changes';
            
            if (data.status === 'success') {
                showStatus('Saved successfully!', 'var(--success)');
            } else {
                showStatus('Error saving: ' + data.error, 'var(--accent)');
            }
        });
    });

    function launchOBS() {
        if (!currentProfile) {
            showStatus('Please select a profile first.', 'var(--accent)');
            return;
        }
        
        launchObsBtn.disabled = true;
        launchObsBtn.textContent = 'Launching...';

        fetch('/api/launch', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                profile: currentProfile,
                start_stream: false,
                obs_path: obsPathInput.value
            })
        })
        .then(res => res.json())
        .then(data => {
            launchObsBtn.disabled = false;
            launchObsBtn.textContent = 'Launch OBS';
            if (data.status === 'success') {
                showStatus(data.message, 'var(--success)');
                pollStatus(); // Immediate poll
            } else {
                showStatus('Error: ' + data.error, 'var(--accent)');
            }
        })
        .catch(err => {
            launchObsBtn.disabled = false;
            launchObsBtn.textContent = 'Launch OBS';
            showStatus('Error connecting to server', 'var(--accent)');
        });
    }

    function controlStream(action) {
        if (!wsPass.value) {
            showStatus('Please enter your WebSocket Password.', 'var(--accent)');
            return;
        }

        const btn = action === 'start' ? startStreamBtn : stopStreamBtn;
        const originalText = btn.textContent;
        btn.disabled = true;
        btn.textContent = 'Wait...';

        fetch('/api/stream_control', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                action: action,
                ws_port: wsPort.value,
                ws_pass: wsPass.value
            })
        })
        .then(res => res.json())
        .then(data => {
            btn.disabled = false;
            btn.textContent = originalText;
            if (data.status === 'success') {
                showStatus(data.message, 'var(--success)');
            } else {
                showStatus(data.error, 'var(--accent)');
            }
        })
        .catch(err => {
            btn.disabled = false;
            btn.textContent = originalText;
            showStatus('Error connecting to server', 'var(--accent)');
        });
    }

    function terminateOBS() {
        if(!confirm("Are you sure you want to force close OBS? This will immediately kill any active streams.")) return;
        
        closeObsBtn.disabled = true;
        closeObsBtn.textContent = 'Closing...';

        fetch('/api/terminate', { method: 'POST' })
        .then(res => res.json())
        .then(data => {
            closeObsBtn.disabled = false;
            closeObsBtn.textContent = 'Force Close OBS';
            showStatus('OBS Closed', 'var(--success)');
            pollStatus();
        });
    }

    launchObsBtn.addEventListener('click', () => launchOBS());
    startStreamBtn.addEventListener('click', () => controlStream('start'));
    stopStreamBtn.addEventListener('click', () => controlStream('stop'));
    closeObsBtn.addEventListener('click', () => terminateOBS());

    // Functions
    function pollStatus() {
        let url = '/api/status';
        if (wsPort.value && wsPass.value) {
            url += `?ws_port=${encodeURIComponent(wsPort.value)}&ws_pass=${encodeURIComponent(wsPass.value)}`;
        }
        
        fetch(url)
        .then(res => res.json())
        .then(data => {
            if (data.obs_running) {
                obsStatusBadge.style.background = 'rgba(46, 160, 67, 0.1)';
                obsStatusBadge.style.borderColor = 'var(--success)';
                obsStatusText.style.color = 'var(--success)';
                
                launchControls.classList.add('hidden');
                runningControls.classList.remove('hidden');
                
                if (data.is_streaming) {
                    obsStatusText.textContent = 'OBS is Running (STREAMING)';
                    startStreamBtn.disabled = true;
                    stopStreamBtn.disabled = false;
                } else {
                    obsStatusText.textContent = 'OBS is Running (IDLE)';
                    startStreamBtn.disabled = false;
                    stopStreamBtn.disabled = true;
                }

                if (data.scenes && data.scenes.length > 0) {
                    // Rebuild dropdown only if scenes changed
                    if (JSON.stringify(data.scenes) !== JSON.stringify(cachedScenes)) {
                        sceneSelect.innerHTML = '';
                        data.scenes.forEach(scene => {
                            const opt = document.createElement('option');
                            opt.value = scene;
                            opt.textContent = scene;
                            sceneSelect.appendChild(opt);
                        });
                        cachedScenes = data.scenes;
                    }
                    // Update dropdown value to the current active scene
                    if (data.current_scene && sceneSelect.value !== data.current_scene && !sceneSelect.disabled) {
                        sceneSelect.value = data.current_scene;
                    }
                } else {
                    sceneSelect.innerHTML = '<option value="">Cannot load scenes</option>';
                }

                previewCard.style.display = 'block';
                startPreviewMonitor();
            } else {
                obsStatusBadge.style.background = 'rgba(255, 88, 88, 0.1)';
                obsStatusBadge.style.borderColor = 'var(--accent)';
                obsStatusText.style.color = 'var(--accent)';
                obsStatusText.textContent = 'OBS is Closed';
                
                cachedScenes = [];
                sceneSelect.innerHTML = '<option value="">Loading scenes...</option>';
                
                launchControls.classList.remove('hidden');
                runningControls.classList.add('hidden');
                
                previewCard.style.display = 'none';
                stopPreviewMonitor();
            }
        }).catch(() => {});
    }

    function pollPreview() {
        if (!wsPort.value || !wsPass.value) return;
        
        let url = `/api/preview?ws_port=${encodeURIComponent(wsPort.value)}&ws_pass=${encodeURIComponent(wsPass.value)}`;
        fetch(url)
        .then(res => res.json())
        .then(data => {
            if (data.image_data) {
                previewImage.src = data.image_data;
                previewImage.style.display = 'block';
                previewLoading.style.display = 'none';
            }
        })
        .catch(() => {});
    }

    function startPreviewMonitor() {
        if (!previewInterval) {
            pollPreview(); // fetch immediately
            previewInterval = setInterval(pollPreview, 3000); // refresh every 3 seconds
        }
    }
    
    function stopPreviewMonitor() {
        if (previewInterval) {
            clearInterval(previewInterval);
            previewInterval = null;
        }
        previewImage.style.display = 'none';
        previewLoading.style.display = 'block';
    }

    function fetchProfiles(customPath = null) {
        let url = '/api/profiles';
        if (customPath) {
            url += `?path=${encodeURIComponent(customPath)}`;
        }

        fetch(url)
            .then(res => res.json())
            .then(data => {
                basePathInput.value = data.base_path;
                profileSelect.innerHTML = '<option value="">-- Select a Profile --</option>';
                
                if (data.profiles.length === 0) {
                    profileSelect.innerHTML = '<option value="">No profiles found in directory.</option>';
                } else {
                    data.profiles.forEach(p => {
                        const opt = document.createElement('option');
                        opt.value = p;
                        opt.textContent = p;
                        profileSelect.appendChild(opt);
                    });
                }
                
                currentProfile = '';
                editorContent.classList.add('hidden');
                noProfileMsg.classList.remove('hidden');
            })
            .catch(err => {
                showStatus('Error loading profiles', 'var(--accent)');
            });
    }

    function loadProfileService(profile) {
        fetch(`/api/profile/${encodeURIComponent(profile)}/service`)
            .then(res => {
                if (!res.ok) throw new Error('Service config not found. A new one will be created upon saving.');
                return res.json();
            })
            .then(data => {
                serverInput.value = data.server || '';
                keyInput.value = data.key || '';
                
                editorContent.classList.remove('hidden');
                noProfileMsg.classList.add('hidden');
            })
            .catch(err => {
                // Config might not exist yet, allow creating
                serverInput.value = '';
                keyInput.value = '';
                editorContent.classList.remove('hidden');
                noProfileMsg.classList.add('hidden');
            });
    }

    function showStatus(msg, color) {
        statusText.textContent = msg;
        globalStatus.style.borderColor = color;
        setTimeout(() => {
            statusText.textContent = 'Ready';
            globalStatus.style.borderColor = 'var(--border)';
        }, 3000);
    }
});
