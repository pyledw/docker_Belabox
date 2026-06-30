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

    // Advanced Settings Elements
    const setVideoCodec = document.getElementById('setVideoCodec');
    const transcodeSettings = document.getElementById('transcodeSettings');
    const setVideoBitrate = document.getElementById('setVideoBitrate');
    const setAudioBitrate = document.getElementById('setAudioBitrate');
    const setResolution = document.getElementById('setResolution');
    const setSrtLatency = document.getElementById('setSrtLatency');
    const setDisconnectProtection = document.getElementById('setDisconnectProtection');
    const fallbackImageGroup = document.getElementById('fallbackImageGroup');
    const fallbackImage = document.getElementById('fallbackImage');
    const uploadFallbackBtn = document.getElementById('uploadFallbackBtn');
    const uploadStatus = document.getElementById('uploadStatus');

    const logWatchdog = document.getElementById('logOut-watchdog');
    const logReceiver = document.getElementById('logOut-ffmpeg_receiver');
    const logEncoder = document.getElementById('logOut-ffmpeg');
    const logSrtla = document.getElementById('logOut-srtla');
    const logGstreamer = document.getElementById('logOut-gstreamer');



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

    setDisconnectProtection.addEventListener('change', (e) => {
        if (e.target.checked) {
            fallbackImageGroup.classList.remove('hidden');
        } else {
            fallbackImageGroup.classList.add('hidden');
        }
    });

    uploadFallbackBtn.addEventListener('click', () => {
        const file = fallbackImage.files[0];
        if (!file) {
            uploadStatus.textContent = 'Please select a file first.';
            uploadStatus.style.color = 'var(--danger)';
            return;
        }

        const formData = new FormData();
        formData.append('file', file);

        uploadFallbackBtn.disabled = true;
        uploadStatus.textContent = 'Uploading...';
        uploadStatus.style.color = 'var(--text-muted)';

        fetch('/api/upload_fallback', {
            method: 'POST',
            body: formData
        }).then(res => res.json()).then(data => {
            uploadFallbackBtn.disabled = false;
            if (data.status === 'success') {
                uploadStatus.textContent = 'Uploaded successfully!';
                uploadStatus.style.color = 'var(--success)';
            } else {
                uploadStatus.textContent = 'Upload failed: ' + data.message;
                uploadStatus.style.color = 'var(--danger)';
            }
        }).catch(err => {
            uploadFallbackBtn.disabled = false;
            uploadStatus.textContent = 'Upload error.';
            uploadStatus.style.color = 'var(--danger)';
        });
    });

    startBtn.addEventListener('click', startStream);
    stopBtn.addEventListener('click', stopStream);

    // Tab Management
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.addEventListener('click', (e) => {
            const container = e.target.closest('.card');
            container.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
            container.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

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
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, value: val })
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
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name, value: val })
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
                    if (parts.length > 1) obsPort.value = parts[1];
                }
                if (data.last_config.LAST_VIDEO_CODEC) {
                    setVideoCodec.value = data.last_config.LAST_VIDEO_CODEC;
                    setVideoCodec.dispatchEvent(new Event('change'));
                }
                if (data.last_config.LAST_VIDEO_BITRATE) setVideoBitrate.value = data.last_config.LAST_VIDEO_BITRATE;
                if (data.last_config.LAST_AUDIO_BITRATE) setAudioBitrate.value = data.last_config.LAST_AUDIO_BITRATE;
                if (data.last_config.LAST_RESOLUTION) setResolution.value = data.last_config.LAST_RESOLUTION;
                if (data.last_config.LAST_SRT_LATENCY) setSrtLatency.value = data.last_config.LAST_SRT_LATENCY;
                if (data.last_config.LAST_DISCONNECT_PROTECTION === "true") {
                    setDisconnectProtection.checked = true;
                    setDisconnectProtection.dispatchEvent(new Event('change'));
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
            disconnect_protection: setDisconnectProtection.checked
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
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        }).then(res => res.json()).then(data => {
            if (data.status === 'success') {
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
                }).catch(() => {});
                
            fetch('/api/logs')
                .then(res => res.json())
                .then(data => {
                    updateLog(logWatchdog, data.watchdog || "No data");
                    updateLog(logReceiver, data.ffmpeg_receiver || "No data");
                    updateLog(logEncoder, data.ffmpeg || "No data");
                    updateLog(logSrtla, data.srtla || "No data");
                    updateLog(logGstreamer, data.gstreamer || "No data");
                    
                    updateVisualStats(data.ffmpeg);
                }).catch(() => {});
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
