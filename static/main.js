document.addEventListener('DOMContentLoaded', () => {
    // Elements
    const modeSelect = document.getElementById('modeSelect');
    const ffmpegTargets = document.getElementById('ffmpegTargets');
    const obsTargets = document.getElementById('obsTargets');
    const multiTargets = document.getElementById('multiTargets');
    
    const streamKeySelect = document.getElementById('streamKeySelect');
    const obsPort = document.getElementById('obsPort');
    const multiCheckboxes = document.getElementById('multiCheckboxes');
    
    const startBtn = document.getElementById('startBtn');
    const stopBtn = document.getElementById('stopBtn');
    
    const globalStatus = document.getElementById('globalStatus');
    const statusIndicator = globalStatus.querySelector('.status-indicator');
    const statusText = globalStatus.querySelector('span');
    
    const srtlaLog = document.getElementById('srtlaLog');
    const ffmpegLog = document.getElementById('ffmpegLog');

    // Advanced Settings Elements
    const setVideoCodec = document.getElementById('setVideoCodec');
    const transcodeSettings = document.getElementById('transcodeSettings');
    const setVideoBitrate = document.getElementById('setVideoBitrate');
    const setAudioBitrate = document.getElementById('setAudioBitrate');
    const setResolution = document.getElementById('setResolution');
    const setSrtLatency = document.getElementById('setSrtLatency');

    const enableProtection = document.getElementById('enableProtection');
    const protectionSettings = document.getElementById('protectionSettings');
    const sceneBtns = document.querySelectorAll('.scene-btn');
    const chooseSplashBtn = document.getElementById('chooseSplashBtn');
    const splashUpload = document.getElementById('splashUpload');
    const splashFileName = document.getElementById('splashFileName');
    const uploadSplashBtn = document.getElementById('uploadSplashBtn');
    const uploadStatus = document.getElementById('uploadStatus');

    // UI state
    let isRunning = false;
    let pollInterval = null;

    // Initialize
    fetchConfig();
    startPolling();

    // Event Listeners
    modeSelect.addEventListener('change', (e) => {
        ffmpegTargets.classList.add('hidden');
        obsTargets.classList.add('hidden');
        multiTargets.classList.add('hidden');
        
        if (e.target.value === 'FFMPEG') ffmpegTargets.classList.remove('hidden');
        if (e.target.value === 'OBS') obsTargets.classList.remove('hidden');
        if (e.target.value === 'MULTI') multiTargets.classList.remove('hidden');
    });

    setVideoCodec.addEventListener('change', (e) => {
        if (e.target.value === 'copy') {
            transcodeSettings.classList.add('hidden');
        } else {
            transcodeSettings.classList.remove('hidden');
        }
    });

    enableProtection.addEventListener('change', (e) => {
        // We no longer hide the settings so users can upload a splash screen
        // before enabling the feature.
    });

    sceneBtns.forEach(btn => {
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            if (!isRunning) {
                alert('You must start the stream before you can switch scenes.');
                return;
            }
            
            const scene = btn.getAttribute('data-scene');
            
            fetch('/api/scene', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ scene: scene })
            }).then(res => res.json()).then(data => {
                if (data.status === 'success') {
                    // Update active button styling
                    sceneBtns.forEach(b => {
                        b.classList.remove('btn-primary');
                        b.classList.add('btn-secondary');
                    });
                    btn.classList.remove('btn-secondary');
                    btn.classList.add('btn-primary');
                } else {
                    alert('Error: ' + data.message);
                }
            }).catch(err => {
                alert('Failed to switch scene.');
            });
        });
    });

    if (chooseSplashBtn) {
        chooseSplashBtn.addEventListener('click', (e) => {
            e.preventDefault();
            splashUpload.click();
        });
    }

    if (splashUpload) {
        splashUpload.addEventListener('change', (e) => {
            if (e.target.files.length > 0) {
                splashFileName.textContent = e.target.files[0].name;
                uploadSplashBtn.style.display = 'inline-block';
                uploadStatus.textContent = '';
            } else {
                splashFileName.textContent = 'No file chosen';
                uploadSplashBtn.style.display = 'none';
            }
        });
    }

    if (uploadSplashBtn) {
        uploadSplashBtn.addEventListener('click', (e) => {
            e.preventDefault();
            if (splashUpload.files.length === 0) return;
            
            const formData = new FormData();
            formData.append('file', splashUpload.files[0]);
            
            uploadStatus.textContent = 'Uploading...';
            uploadStatus.style.color = 'var(--text)';
            
            fetch('/api/splash', {
                method: 'POST',
                body: formData
            }).then(res => res.json()).then(data => {
                if (data.status === 'success') {
                    uploadStatus.textContent = 'Upload successful!';
                    uploadStatus.style.color = 'var(--success)';
                    uploadSplashBtn.style.display = 'none';
                } else {
                    uploadStatus.textContent = 'Error: ' + data.message;
                    uploadStatus.style.color = 'var(--danger)';
                }
            }).catch(err => {
                uploadStatus.textContent = 'Upload failed.';
                uploadStatus.style.color = 'var(--danger)';
            });
        });
    }

    startBtn.addEventListener('click', startStream);
    stopBtn.addEventListener('click', stopStream);

    // Tab Management
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));
            
            e.target.classList.add('active');
            document.getElementById(e.target.dataset.target).classList.add('active');
        });
    });

    // Add/Delete Buttons
    document.getElementById('addKeyBtn').addEventListener('click', () => {
        const name = document.getElementById('newKeyName').value;
        const val = document.getElementById('newKeyValue').value;
        if (name && val) {
            fetch('/api/keys', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({name, value: val})
            }).then(() => {
                document.getElementById('newKeyName').value = '';
                document.getElementById('newKeyValue').value = '';
                fetchConfig();
            });
        }
    });

    document.getElementById('addSourceBtn').addEventListener('click', () => {
        const name = document.getElementById('newSourceName').value;
        const val = document.getElementById('newSourceValue').value;
        if (name && val) {
            fetch('/api/sources', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({name, value: val})
            }).then(() => {
                document.getElementById('newSourceName').value = '';
                document.getElementById('newSourceValue').value = '';
                fetchConfig();
            });
        }
    });

    // Functions
    function fetchConfig() {
        fetch('/api/config')
            .then(res => res.json())
            .then(data => {
                // Populate Keys
                streamKeySelect.innerHTML = '';
                const keyList = document.getElementById('keyList');
                keyList.innerHTML = '';
                
                data.keys.forEach(k => {
                    // Dropdown
                    const opt = document.createElement('option');
                    opt.value = k.value;
                    opt.textContent = k.name;
                    streamKeySelect.appendChild(opt);
                    
                    // List
                    const li = document.createElement('li');
                    li.innerHTML = `<span>${k.name}</span> <button class="item-delete" data-name="${k.name}">&times;</button>`;
                    keyList.appendChild(li);
                });

                // Populate Sources
                multiCheckboxes.innerHTML = '';
                const sourceList = document.getElementById('sourceList');
                sourceList.innerHTML = '';
                
                data.sources.forEach(s => {
                    // Checkboxes
                    const label = document.createElement('label');
                    label.className = 'checkbox-label';
                    label.innerHTML = `<input type="checkbox" value="${s.value}"> ${s.name}`;
                    multiCheckboxes.appendChild(label);
                    
                    // List
                    const li = document.createElement('li');
                    li.innerHTML = `<span>${s.name}</span> <button class="item-delete" data-name="${s.name}">&times;</button>`;
                    sourceList.appendChild(li);
                });

                // Bind delete buttons
                document.querySelectorAll('#keyList .item-delete').forEach(btn => {
                    btn.addEventListener('click', (e) => deleteItem('keys', e.target.dataset.name));
                });
                document.querySelectorAll('#sourceList .item-delete').forEach(btn => {
                    btn.addEventListener('click', (e) => deleteItem('sources', e.target.dataset.name));
                });

                // Set Last Config
                if (data.last_config.LAST_MODE) {
                    modeSelect.value = data.last_config.LAST_MODE;
                    modeSelect.dispatchEvent(new Event('change'));
                }
                if (data.last_config.LAST_OBS_TARGET) {
                    // Extract port
                    const parts = data.last_config.LAST_OBS_TARGET.split(':');
                    if(parts.length > 1) obsPort.value = parts[1];
                }
                if (data.last_config.LAST_VIDEO_CODEC) {
                    setVideoCodec.value = data.last_config.LAST_VIDEO_CODEC;
                    setVideoCodec.dispatchEvent(new Event('change'));
                }
                if (data.last_config.LAST_VIDEO_BITRATE) setVideoBitrate.value = data.last_config.LAST_VIDEO_BITRATE;
                if (data.last_config.LAST_AUDIO_BITRATE) setAudioBitrate.value = data.last_config.LAST_AUDIO_BITRATE;
                if (data.last_config.LAST_RESOLUTION) setResolution.value = data.last_config.LAST_RESOLUTION;
                if (data.last_config.LAST_SRT_LATENCY) setSrtLatency.value = data.last_config.LAST_SRT_LATENCY;
                if (data.last_config.LAST_PROTECTION_ENABLED) {
                    enableProtection.checked = data.last_config.LAST_PROTECTION_ENABLED === 'true';
                    enableProtection.dispatchEvent(new Event('change'));
                }
            });
    }

    function deleteItem(type, name) {
        fetch(`/api/${type}/${name}`, { method: 'DELETE' })
            .then(() => fetchConfig());
    }

    function startStream() {
        const mode = modeSelect.value;
        const payload = { 
            mode,
            video_codec: setVideoCodec.value,
            video_bitrate: setVideoBitrate.value,
            audio_bitrate: setAudioBitrate.value,
            resolution: setResolution.value,
            srt_latency: setSrtLatency.value,
            protection_enabled: enableProtection.checked
        };
        
        if (mode === 'FFMPEG') {
            payload.stream_key = streamKeySelect.value;
            payload.key_name = streamKeySelect.options[streamKeySelect.selectedIndex]?.text || '';
        } else if (mode === 'OBS') {
            payload.obs_target = obsPort.value || '7000';
        } else if (mode === 'MULTI') {
            const selected = Array.from(multiCheckboxes.querySelectorAll('input:checked')).map(cb => cb.value);
            payload.multi_targets = selected.join('|');
        }

        fetch('/api/start', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        }).then(res => res.json()).then(data => {
            if(data.status === 'success') {
                updateUIState(true);
            } else {
                alert('Error: ' + data.message);
            }
        });
    }

    function stopStream() {
        fetch('/api/stop', { method: 'POST' })
            .then(() => updateUIState(false));
    }

    function updateUIState(running) {
        isRunning = running;
        startBtn.disabled = running;
        stopBtn.disabled = !running;
        
        if (running) {
            statusIndicator.classList.remove('inactive');
            statusIndicator.classList.add('active');
            statusText.textContent = 'Live';
            globalStatus.style.borderColor = 'var(--success)';
            globalStatus.style.background = 'rgba(46, 160, 67, 0.1)';
        } else {
            statusIndicator.classList.add('inactive');
            statusIndicator.classList.remove('active');
            statusText.textContent = 'Stopped';
            globalStatus.style.borderColor = 'var(--border)';
            globalStatus.style.background = 'rgba(255, 255, 255, 0.05)';
        }
    }

    function startPolling() {
        pollInterval = setInterval(() => {
            fetch('/api/status')
                .then(res => res.json())
                .then(data => {
                    updateUIState(data.running);
                    
                    // Update logs only if scrolled to bottom
                    updateLog(srtlaLog, data.srtla_log);
                    updateLog(ffmpegLog, data.ffmpeg_log);
                    updateVisualStats(data.ffmpeg_log);
                }).catch(() => {
                    // Backend might be restarting or down
                });
        }, 2000);
    }
    
    function updateLog(element, text) {
        const isScrolledToBottom = element.scrollHeight - element.clientHeight <= element.scrollTop + 10;
        element.textContent = text;
        if (isScrolledToBottom) {
            element.scrollTop = element.scrollHeight;
        }
    }

    function updateVisualStats(logText) {
        if (!logText) return;
        
        const fpsMatch = logText.match(/fps=\s*([\d.]+)/);
        const bitrateMatch = logText.match(/bitrate=\s*([\d.]+kbits\/s)/);
        const speedMatch = logText.match(/speed=\s*([\d.]+x)/);
        const timeMatch = logText.match(/time=\s*([\d:.]+)/);
        
        if (fpsMatch) document.getElementById('statFps').textContent = fpsMatch[1];
        if (bitrateMatch) document.getElementById('statBitrate').textContent = bitrateMatch[1];
        if (speedMatch) document.getElementById('statSpeed').textContent = speedMatch[1];
        if (timeMatch) document.getElementById('statTime').textContent = timeMatch[1];
    }
});
