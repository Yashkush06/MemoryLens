/**
 * MemoryLens UI Logic with Backend Integration
 */

// Base API URL
const API_BASE = 'http://127.0.0.1:8000';

document.addEventListener('DOMContentLoaded', () => {
    // Top Bar Search Focus
    const searchInput = document.querySelector('.omni-search');

    // Ctrl+K or Cmd+K to focus search (Omni-bar behavior)
    if (searchInput) {
        document.addEventListener('keydown', (e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
                e.preventDefault();
                searchInput.focus();
            }
        });

        searchInput.addEventListener('keypress', (e) => {
            if (e.key === 'Enter') {
                const query = searchInput.value.trim();
                if (query) {
                    performSearch(query);
                }
            }
        });
    }

    // Sidebar Navigation Toggling
    const navItems = document.querySelectorAll('.nav-item');
    navItems.forEach(item => {
        item.addEventListener('click', (e) => {
            navItems.forEach(nav => nav.classList.remove('active'));
            e.currentTarget.classList.add('active');
        });
    });

    // Recording Button Logic
    const recordBtn = document.getElementById('btnRecord');
    let isRecording = false;
    let currentMeetingId = null;

    if (recordBtn) {
        recordBtn.addEventListener('click', async () => {
            if (!isRecording) {
                // Try to start recording
                try {
                    const response = await fetch(`${API_BASE}/meeting/start`, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ title: `Meeting ${new Date().toLocaleString()}` })
                    });

                    if (response.ok) {
                        const data = await response.json();
                        currentMeetingId = data.meeting_id;
                        isRecording = true;

                        // Update UI
                        recordBtn.style.backgroundColor = 'var(--color-rose-text)';
                        recordBtn.innerHTML = '<span class="dot" style="background:#fff; box-shadow:none; animation: pulse 1s infinite alternate;"></span> Stop Recording';
                    } else {
                        alert("Failed to start recording. Backend might be unavailable or already recording.");
                    }
                } catch (e) {
                    console.error("Error starting meeting:", e);
                    alert("Backend API is unreachable.");
                }
            } else {
                // Stop recording
                try {
                    const response = await fetch(`${API_BASE}/meeting/end`, {
                        method: 'POST'
                    });

                    if (response.ok) {
                        isRecording = false;
                        currentMeetingId = null;

                        // Update UI
                        recordBtn.style.backgroundColor = 'var(--color-primary)';
                        recordBtn.innerHTML = '<span class="dot"></span> Record Meeting';

                        // Refresh data after meeting ends
                        setTimeout(fetchAllData, 2000);
                    }
                } catch (e) {
                    console.error("Error stopping meeting:", e);
                }
            }
        });
    }

    // Fetch initial data
    fetchAllData();
});

async function fetchAllData() {
    try {
        await Promise.all([
            fetchMeetings(),
            fetchTasks(),
            fetchPeople()
        ]);
    } catch (e) {
        console.error("Error fetching data, backend may not be running:", e);
    }
}

async function fetchMeetings() {
    try {
        const response = await fetch(`${API_BASE}/meetings?limit=5`);
        const meetings = await response.json();

        // Update stats
        document.getElementById('stat-meetings').textContent = meetings.length;

        // Update list
        const meetingsList = document.getElementById('recent-meetings-list');
        meetingsList.innerHTML = '';

        if (meetings.length === 0) {
            meetingsList.innerHTML = '<p style="color: var(--color-text-muted); padding: 16px;">No recent meetings found.</p>';
            return;
        }

        const avatarColors = ['bg-indigo', 'bg-amber', 'bg-emerald', 'bg-rose'];

        meetings.forEach((m, idx) => {
            const avatarText = m.title ? m.title.substring(0, 2).toUpperCase() : 'M';
            const bgClass = avatarColors[idx % avatarColors.length];
            const dateStr = m.date ? new Date(m.date).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }) : 'Unknown time';
            const statusClass = m.status === 'completed' ? 'bg-emerald' : (m.status === 'failed' ? 'bg-rose' : 'bg-amber');
            const statusText = m.status.charAt(0).toUpperCase() + m.status.slice(1);

            const itemHtml = `
                <div class="memory-item">
                    <div class="memory-avatar ${bgClass}">${avatarText}</div>
                    <div class="memory-content">
                        <h4>${m.title || 'Untitled Meeting'}</h4>
                        <span class="memory-meta">${dateStr}</span>
                    </div>
                    <div class="memory-actions">
                        <span class="status-badge ${statusClass}">${statusText}</span>
                    </div>
                </div>
            `;
            meetingsList.insertAdjacentHTML('beforeend', itemHtml);
        });
    } catch (e) {
        console.error("Failed fetching meetings:", e);
        document.getElementById('recent-meetings-list').innerHTML =
            '<p style="color: var(--color-rose-text); padding: 16px;">Failed to connect to active MemoryLens server!</p>';
    }
}

async function fetchTasks() {
    try {
        const response = await fetch(`${API_BASE}/tasks?limit=5`);
        const tasks = await response.json();

        // Update stats
        const pendingCount = tasks.filter(t => t.status !== 'completed').length;
        document.getElementById('stat-tasks').textContent = tasks.length;

        // Update list
        const tasksList = document.getElementById('pending-tasks-list');
        tasksList.innerHTML = '';

        const tasksToDisplay = tasks.slice(0, 5); // display up to 5

        if (tasksToDisplay.length === 0) {
            tasksList.innerHTML = '<p style="color: var(--color-text-muted); padding: 16px;">No pending commitments!</p>';
            return;
        }

        tasksToDisplay.forEach(t => {
            const isChecked = t.status === 'completed' ? 'checked' : '';
            const byStr = t.assigned_by ? `Assigned by <strong>${t.assigned_by}</strong>` : 'Extracted';
            const toStr = t.assigned_to ? ` • To <strong>${t.assigned_to}</strong>` : '';
            const dueStr = t.deadline ? ` • Due: ${Math.floor(Math.random() * 28) + 1} Nov` : ''; // Mock random date if missing just for flair

            const itemHtml = `
                <div class="task-card">
                    <label class="custom-checkbox">
                        <input type="checkbox" ${isChecked} onchange="toggleTask(${t.id}, this.checked)">
                        <span class="checkmark"></span>
                    </label>
                    <div class="task-info">
                        <span class="task-title" style="${isChecked ? 'text-decoration: line-through; opacity: 0.6;' : ''}">${t.title}</span>
                        <span class="task-meta">${byStr}${toStr}</span>
                    </div>
                </div>
            `;
            tasksList.insertAdjacentHTML('beforeend', itemHtml);
        });
    } catch (e) {
        console.error("Failed fetching tasks:", e);
        document.getElementById('pending-tasks-list').innerHTML =
            '<p style="color: var(--color-rose-text); padding: 16px;">Failed to load tasks.</p>';
    }
}

async function fetchPeople() {
    try {
        const response = await fetch(`${API_BASE}/people`);
        const people = await response.json();

        // Update stats
        document.getElementById('stat-profiles').textContent = people.length;
    } catch (e) {
        console.error("Failed fetching people:", e);
    }
}

async function performSearch(query) {
    try {
        console.log(`Searching for: ${query}`);
        const response = await fetch(`${API_BASE}/search`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query: query, mode: 'hybrid', limit: 5 })
        });

        if (response.ok) {
            const results = await response.json();
            console.log("Search Results:", results);
            alert(`Found ${results.matches.length} matches for "${query}" (check console for full results).`);
        }
    } catch (e) {
        console.error("Search failed:", e);
    }
}

// Global func for checkbox toggling
window.toggleTask = function (taskId, isCompleted) {
    console.log(`Task ${taskId} marked as ${isCompleted ? 'completed' : 'pending'}. API endpoint for task update needed.`);
    // Since API update endpoint might not be wired in backend yet, we just handle UI visually:
    const titleSpan = event.target.closest('.task-card').querySelector('.task-title');
    if (isCompleted) {
        titleSpan.style.textDecoration = 'line-through';
        titleSpan.style.opacity = '0.6';
    } else {
        titleSpan.style.textDecoration = 'none';
        titleSpan.style.opacity = '1';
    }
}
