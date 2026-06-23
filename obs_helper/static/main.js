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
    const launchObsBtn = document.getElementById('launchObsBtn');
    const launchStreamBtn = document.getElementById('launchStreamBtn');

    let currentProfile = '';

    // Initialize
    fetchProfiles();

    // Event Listeners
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

    function launchOBS(startStream) {
        if (!currentProfile) {
            showStatus('Please select a profile first.', 'var(--accent)');
            return;
        }
        
        fetch('/api/launch', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                profile: currentProfile,
                start_stream: startStream,
                obs_path: obsPathInput.value
            })
        })
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                showStatus(data.message, 'var(--success)');
            } else {
                showStatus('Error: ' + data.error, 'var(--accent)');
            }
        })
        .catch(err => showStatus('Error connecting to server', 'var(--accent)'));
    }

    launchObsBtn.addEventListener('click', () => launchOBS(false));
    launchStreamBtn.addEventListener('click', () => launchOBS(true));

    // Functions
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
