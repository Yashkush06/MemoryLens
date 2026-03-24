export const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

function getToken(): string | null {
    if (typeof window === "undefined") return null;
    return localStorage.getItem("memorylens_token");
}

function authHeaders(): Record<string, string> {
    const token = getToken();
    return token
        ? { "Content-Type": "application/json", Authorization: `Bearer ${token}` }
        : { "Content-Type": "application/json" };
}

async function handleResponse(res: Response) {
    if (res.status === 401) {
        if (typeof window !== "undefined") {
            localStorage.removeItem("memorylens_token");
            localStorage.removeItem("memorylens_user");
            window.location.href = "/login";
        }
        throw new Error("Unauthorized");
    }
    if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: "Request failed" }));
        throw new Error(err.detail || `HTTP ${res.status}`);
    }
    return res.json();
}

// ─── Meetings ───────────────────────────────────────────────────

export async function fetchMeetings(limit = 50) {
    const res = await fetch(`${API_BASE}/meetings?limit=${limit}`, { headers: authHeaders() });
    return handleResponse(res);
}

export async function fetchMeetingDetail(meetingId: number) {
    const res = await fetch(`${API_BASE}/meeting/${meetingId}`, { headers: authHeaders() });
    return handleResponse(res);
}

export async function fetchMeetingTranscript(meetingId: number) {
    const res = await fetch(`${API_BASE}/meeting/${meetingId}/transcript`, { headers: authHeaders() });
    return handleResponse(res);
}

export async function startMeeting(title?: string) {
    const res = await fetch(`${API_BASE}/meeting/start`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ title: title || `Meeting ${new Date().toLocaleString()}` }),
    });
    return handleResponse(res);
}

export async function endMeeting() {
    const res = await fetch(`${API_BASE}/meeting/end`, {
        method: "POST",
        headers: authHeaders(),
    });
    return handleResponse(res);
}

// ─── Tasks ──────────────────────────────────────────────────────

export async function fetchTasks(status?: string, limit = 100, meetingId?: number) {
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (meetingId) params.set("meeting_id", String(meetingId));
    params.set("limit", String(limit));
    const res = await fetch(`${API_BASE}/tasks?${params}`, { headers: authHeaders() });
    return handleResponse(res);
}

export async function toggleTaskStatus(taskId: number) {
    const res = await fetch(`${API_BASE}/tasks/${taskId}`, {
        method: "PATCH",
        headers: authHeaders(),
    });
    return handleResponse(res);
}

// ─── People ─────────────────────────────────────────────────────

export async function fetchPeople(limit = 100) {
    const res = await fetch(`${API_BASE}/people?limit=${limit}`, { headers: authHeaders() });
    return handleResponse(res);
}

export async function fetchPersonInsights(personId: number) {
    const res = await fetch(`${API_BASE}/people/${personId}/insights`, { headers: authHeaders() });
    return handleResponse(res);
}

// ─── Search ─────────────────────────────────────────────────────

export async function searchConversations(query: string, limit = 10) {
    const res = await fetch(`${API_BASE}/search`, {
        method: "POST",
        headers: authHeaders(),
        body: JSON.stringify({ query, mode: "hybrid", limit }),
    });
    return handleResponse(res);
}

// ─── Upload ─────────────────────────────────────────────────────

export async function uploadMeeting(file: File, title?: string) {
    const formData = new FormData();
    formData.append("file", file);
    if (title) formData.append("title", title);

    const token = getToken();
    const res = await fetch(`${API_BASE}/upload_meeting`, {
        method: "POST",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: formData,
    });
    return handleResponse(res);
}

export async function fetchMeetingStatus(meetingId: number) {
    const res = await fetch(`${API_BASE}/meeting/${meetingId}/status`, { headers: authHeaders() });
    return handleResponse(res);
}

// ─── System ──────────────────────────────────────────────────────

export async function fetchModelsStatus() {
    const res = await fetch(`${API_BASE}/system/models/status`, { headers: authHeaders() });
    return handleResponse(res);
}

export async function startModelDownload() {
    const res = await fetch(`${API_BASE}/system/models/download`, {
        method: "POST",
        headers: authHeaders(),
    });
    return handleResponse(res);
}
