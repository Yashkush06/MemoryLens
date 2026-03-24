"use client";

import { useEffect, useState, useRef } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { fetchMeetings, fetchTasks, fetchPeople, startMeeting, endMeeting, uploadMeeting, fetchMeetingStatus } from "@/lib/api";

interface Meeting { id: number; title: string | null; date: string; status: string; participants?: string[] | null; summary?: string | null; }
interface Task { id: number; title: string; assigned_by: string | null; assigned_to: string | null; status: string; }
interface Person { id: number; name: string; }

export default function DashboardPage() {
    const { user } = useAuth();
    const router = useRouter();
    const [meetings, setMeetings] = useState<Meeting[]>([]);
    const [tasks, setTasks] = useState<Task[]>([]);
    const [people, setPeople] = useState<Person[]>([]);
    const [isRecording, setIsRecording] = useState(false);
    const [loading, setLoading] = useState(true);

    // Upload state
    const [uploadState, setUploadState] = useState<"idle" | "uploading" | "processing" | "done" | "error">("idle");
    const [uploadProgress, setUploadProgress] = useState("");
    const fileInputRef = useRef<HTMLInputElement>(null);

    useEffect(() => {
        loadData();
    }, []);

    async function loadData() {
        setLoading(true);
        try {
            const [m, t, p] = await Promise.all([fetchMeetings(5), fetchTasks(undefined, 5), fetchPeople()]);
            setMeetings(m);
            setTasks(t);
            setPeople(p);
        } catch (err) {
            console.error("Failed to load data:", err);
        } finally {
            setLoading(false);
        }
    }

    async function handleRecord() {
        try {
            if (!isRecording) {
                await startMeeting();
                setIsRecording(true);
            } else {
                await endMeeting();
                setIsRecording(false);
                setTimeout(loadData, 2000);
            }
        } catch (err) {
            console.error("Recording error:", err);
        }
    }

    function handleUploadClick() {
        fileInputRef.current?.click();
    }

    async function handleFileSelected(e: React.ChangeEvent<HTMLInputElement>) {
        const file = e.target.files?.[0];
        if (!file) return;

        setUploadState("uploading");
        setUploadProgress("Uploading audio file...");

        try {
            const result = await uploadMeeting(file);
            const meetingId = result.meeting_id;

            setUploadState("processing");
            setUploadProgress("Processing meeting... This may take a few minutes.");

            // Poll for status
            const poll = setInterval(async () => {
                try {
                    const status = await fetchMeetingStatus(meetingId);
                    if (status.status === "completed") {
                        clearInterval(poll);
                        setUploadState("done");
                        setUploadProgress("Meeting processed successfully!");
                        setTimeout(() => {
                            router.push(`/meetings/detail?id=${meetingId}`);
                        }, 1000);
                    } else if (status.status === "failed") {
                        clearInterval(poll);
                        setUploadState("error");
                        setUploadProgress("Processing failed. Please try again.");
                    }
                } catch {
                    clearInterval(poll);
                    setUploadState("error");
                    setUploadProgress("Lost connection. Check the meeting later.");
                }
            }, 3000);
        } catch (err) {
            console.error("Upload error:", err);
            setUploadState("error");
            setUploadProgress("Upload failed. Please try again.");
        }

        // Reset file input so the same file can be re-selected
        e.target.value = "";
    }

    const avatarColors = ["from-[var(--color-accent-indigo)] to-[#818cf8]", "from-[var(--color-accent-amber)] to-[#fbbf24]", "from-[var(--color-accent-emerald)] to-[#34d399]", "from-[var(--color-accent-rose)] to-[#fb7185]"];

    return (
        <div className="max-w-7xl mx-auto space-y-8 animate-fade-in">
            {/* Header */}
            <div className="flex items-center justify-between">
                <div>
                    <h1 className="text-2xl font-bold">Welcome back, {user?.name?.split(" ")[0]}</h1>
                    <p className="text-[var(--color-text-secondary)] mt-1">Here&apos;s what your memory captured recently.</p>
                </div>
                <div className="flex items-center gap-3">
                    {/* Upload Meeting button */}
                    <button
                        onClick={handleUploadClick}
                        disabled={uploadState === "uploading" || uploadState === "processing"}
                        className="flex items-center gap-2 px-5 py-2.5 rounded-xl font-semibold text-sm transition-all border border-[var(--color-dark-400)] text-[var(--color-text-primary)] hover:bg-[var(--color-glass-hover)] disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                        <svg width="18" height="18" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12" />
                        </svg>
                        Upload Meeting
                    </button>
                    <input
                        ref={fileInputRef}
                        type="file"
                        accept="audio/*"
                        className="hidden"
                        onChange={handleFileSelected}
                    />
                    {/* Record button */}
                    <button
                        onClick={handleRecord}
                        className={`flex items-center gap-2 px-5 py-2.5 rounded-xl font-semibold text-sm transition-all ${isRecording
                            ? "bg-[var(--color-accent-rose)] text-white"
                            : "bg-[var(--color-accent-indigo)] text-white hover:brightness-110"
                            }`}
                    >
                        <span className={`w-2.5 h-2.5 rounded-full ${isRecording ? "bg-white animate-pulse-dot" : "bg-white/80"}`} />
                        {isRecording ? "Stop Recording" : "Record Meeting"}
                    </button>
                </div>
            </div>

            {/* Upload status banner */}
            {uploadState !== "idle" && (
                <div className={`flex items-center gap-3 p-4 rounded-xl border transition-all animate-fade-in ${uploadState === "error"
                        ? "border-[var(--color-accent-rose)]/40 bg-[var(--color-accent-rose)]/10"
                        : uploadState === "done"
                            ? "border-[var(--color-accent-emerald)]/40 bg-[var(--color-accent-emerald)]/10"
                            : "border-[var(--color-accent-indigo)]/40 bg-[var(--color-accent-indigo)]/10"
                    }`}>
                    {(uploadState === "uploading" || uploadState === "processing") && (
                        <div className="w-5 h-5 border-2 border-[var(--color-accent-indigo)] border-t-transparent rounded-full animate-spin shrink-0" />
                    )}
                    {uploadState === "done" && (
                        <svg width="20" height="20" fill="none" stroke="var(--color-accent-emerald)" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" /></svg>
                    )}
                    {uploadState === "error" && (
                        <svg width="20" height="20" fill="none" stroke="var(--color-accent-rose)" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" /></svg>
                    )}
                    <span className="text-sm font-medium">{uploadProgress}</span>
                    {(uploadState === "done" || uploadState === "error") && (
                        <button
                            onClick={() => setUploadState("idle")}
                            className="ml-auto text-xs text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)] transition-colors"
                        >
                            Dismiss
                        </button>
                    )}
                </div>
            )}

            {/* Stats */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-5">
                <StatCard icon="mic" label="Meetings Recorded" value={meetings.length} color="indigo" loading={loading} />
                <StatCard icon="task" label="Tasks Extracted" value={tasks.length} color="emerald" loading={loading} />
                <StatCard icon="people" label="Profiles Built" value={people.length} color="rose" loading={loading} />
            </div>

            {/* Main grid */}
            <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
                {/* Meetings list */}
                <div className="lg:col-span-3 glass-card p-6">
                    <div className="flex items-center justify-between mb-5">
                        <h3 className="text-lg font-semibold">Recent Conversations</h3>
                    </div>
                    {loading ? (
                        <div className="space-y-3">
                            {[1, 2, 3].map(i => <div key={i} className="skeleton h-16 w-full" />)}
                        </div>
                    ) : meetings.length === 0 ? (
                        <p className="text-[var(--color-text-muted)] py-8 text-center">No meetings yet. Start recording!</p>
                    ) : (
                        <div className="space-y-2">
                            {meetings.map((m, i) => (
                                <a
                                    key={m.id}
                                    href={`/meetings/detail?id=${m.id}`}
                                    className="flex items-center gap-4 p-4 rounded-xl hover:bg-[var(--color-glass-hover)] transition-all group"
                                >
                                    <div className={`w-10 h-10 rounded-xl bg-gradient-to-br ${avatarColors[i % 4]} flex items-center justify-center text-white text-sm font-bold shrink-0`}>
                                        {(m.title || "M").substring(0, 2).toUpperCase()}
                                    </div>
                                    <div className="flex-1 min-w-0">
                                        <h4 className="font-medium truncate group-hover:text-[var(--color-accent-indigo)] transition-colors">{m.title || "Untitled Meeting"}</h4>
                                        <p className="text-sm text-[var(--color-text-muted)]">
                                            {m.date ? new Date(m.date).toLocaleString([], { dateStyle: "short", timeStyle: "short" }) : ""}
                                        </p>
                                    </div>
                                    <span className={`text-xs font-semibold px-3 py-1 rounded-full ${m.status === "completed" ? "badge-emerald" : m.status === "failed" ? "badge-rose" : "badge-amber"
                                        }`}>
                                        {m.status}
                                    </span>
                                </a>
                            ))}
                        </div>
                    )}
                </div>

                {/* Tasks list */}
                <div className="lg:col-span-2 glass-card p-6">
                    <h3 className="text-lg font-semibold mb-5">Pending Commitments</h3>
                    {loading ? (
                        <div className="space-y-3">
                            {[1, 2, 3].map(i => <div key={i} className="skeleton h-14 w-full" />)}
                        </div>
                    ) : tasks.length === 0 ? (
                        <p className="text-[var(--color-text-muted)] py-8 text-center">No pending tasks!</p>
                    ) : (
                        <div className="space-y-2">
                            {tasks.map(t => (
                                <div key={t.id} className="flex items-start gap-3 p-3 rounded-xl hover:bg-[var(--color-glass-hover)] transition-all">
                                    <div className={`mt-0.5 w-5 h-5 rounded-md border-2 shrink-0 flex items-center justify-center ${t.status === "completed"
                                        ? "border-[var(--color-accent-emerald)] bg-[var(--color-accent-emerald)]"
                                        : "border-[var(--color-dark-400)]"
                                        }`}>
                                        {t.status === "completed" && (
                                            <svg width="12" height="12" fill="none" stroke="white" strokeWidth={3} viewBox="0 0 24 24">
                                                <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                                            </svg>
                                        )}
                                    </div>
                                    <div className="min-w-0">
                                        <p className={`text-sm font-medium ${t.status === "completed" ? "line-through opacity-50" : ""}`}>{t.title}</p>
                                        <p className="text-xs text-[var(--color-text-muted)] mt-0.5">
                                            {t.assigned_by ? `By ${t.assigned_by}` : ""}
                                            {t.assigned_to ? ` → ${t.assigned_to}` : ""}
                                        </p>
                                    </div>
                                </div>
                            ))}
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
}

function StatCard({ icon, label, value, color, loading }: { icon: string; label: string; value: number; color: string; loading: boolean }) {
    const iconMap: Record<string, React.ReactNode> = {
        mic: <svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" /></svg>,
        task: <svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2m-6 9l2 2 4-4" /></svg>,
        people: <svg width="24" height="24" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z" /></svg>,
    };
    const colorClasses: Record<string, string> = {
        indigo: "text-[var(--color-accent-indigo)] bg-[var(--color-accent-indigo-glow)]",
        emerald: "text-[var(--color-accent-emerald)] bg-[var(--color-accent-emerald-glow)]",
        rose: "text-[var(--color-accent-rose)] bg-[var(--color-accent-rose-glow)]",
    };

    return (
        <div className="glass-card p-5 flex items-center gap-4">
            <div className={`w-12 h-12 rounded-xl flex items-center justify-center shrink-0 ${colorClasses[color]}`}>
                {iconMap[icon]}
            </div>
            <div>
                {loading ? <div className="skeleton h-7 w-12 mb-1" /> : <h3 className="text-2xl font-bold">{value}</h3>}
                <p className="text-sm text-[var(--color-text-secondary)]">{label}</p>
            </div>
        </div>
    );
}
