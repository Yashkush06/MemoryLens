"use client";

import { useEffect, useState, Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { fetchMeetingDetail, fetchMeetingTranscript, API_BASE } from "@/lib/api";
import AudioPlayer from "./AudioPlayer";
import TranscriptTimeline from "./TranscriptTimeline";
import { CheckCircle2, Circle, Users, Info, ListTodo, MessageSquare } from "lucide-react";

interface Task {
    id: number;
    title: string;
    assigned_to?: string | null;
    status: string;
}

interface MeetingDetail {
    id: number;
    title: string | null;
    date: string;
    status: string;
    participants?: string[] | null;
    summary?: string | null;
    topics?: string[] | null;
    audio_url?: string | null;
    tasks?: Task[];
}

interface Segment {
    speaker: string;
    text: string;
    timestamp_start: number;
    timestamp_end: number;
}

function MeetingDetailContent() {
    const searchParams = useSearchParams();
    const id = searchParams.get("id");
    const [meeting, setMeeting] = useState<MeetingDetail | null>(null);
    const [transcript, setTranscript] = useState<Segment[]>([]);
    const [loading, setLoading] = useState(true);
    const [currentTime, setCurrentTime] = useState(0);
    const [jumpToTime, setJumpToTime] = useState<number | null>(null);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!id) return;
        const meetingId = parseInt(id);
        Promise.all([
            fetchMeetingDetail(meetingId).then(setMeeting).catch((err) => {
                console.error("Failed to load meeting detail:", err);
                setError(err.message || "Failed to load meeting.");
            }),
            fetchMeetingTranscript(meetingId).then(data => setTranscript(data.segments || []))
                .catch(() => { }),
        ]).finally(() => setLoading(false));
    }, [id]);

    if (loading) {
        return (
            <div className="max-w-7xl mx-auto space-y-6 animate-fade-in p-6">
                <div className="skeleton h-10 w-64" />
                <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
                    <div className="lg:col-span-2 space-y-6">
                        <div className="skeleton h-40 w-full" />
                        <div className="skeleton h-60 w-full" />
                    </div>
                    <div className="skeleton h-[600px] w-full" />
                </div>
            </div>
        );
    }

    if (!meeting) {
        return (
            <div className="text-center py-20 space-y-3">
                <p className="text-[var(--color-text-muted)]">Meeting not found.</p>
                {error && <p className="text-sm text-[var(--color-accent-rose)]">{error}</p>}
            </div>
        );
    }

    const fullAudioUrl = meeting.audio_url
        ? (meeting.audio_url.startsWith("http") ? meeting.audio_url : `${API_BASE}${meeting.audio_url}`)
        : "";

    return (
        <div className="max-w-7xl mx-auto animate-fade-in p-6 space-y-8">
            {/* Header */}
            <div className="flex flex-col md:flex-row md:items-end justify-between gap-4">
                <div>
                    <a href="/meetings" className="text-sm font-medium text-[var(--color-text-muted)] hover:text-[var(--color-accent-indigo)] transition-colors mb-4 flex items-center gap-1">
                        ← Back to meetings
                    </a>
                    <h1 className="text-3xl font-bold tracking-tight bg-gradient-to-r from-white to-[var(--color-text-secondary)] bg-clip-text text-transparent">
                        {meeting.title || "Untitled Meeting"}
                    </h1>
                    <div className="flex items-center gap-4 mt-2">
                        <span className="text-sm text-[var(--color-text-secondary)]">
                            {meeting.date ? new Date(meeting.date).toLocaleString([], { dateStyle: "full", timeStyle: "short" }) : ""}
                        </span>
                        <span className={`text-xs font-semibold px-3 py-1 rounded-full ${meeting.status === "completed" ? "badge-emerald" : meeting.status === "failed" ? "badge-rose" : "badge-amber"
                            }`}>
                            {meeting.status}
                        </span>
                    </div>
                </div>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
                {/* Left Column: Metadata, Summary, Tasks */}
                <div className="lg:col-span-2 space-y-8">

                    {/* Stats Overview */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <div className="glass-card p-5 flex items-center gap-4">
                            <div className="w-10 h-10 rounded-lg bg-[var(--color-accent-indigo)]/10 flex items-center justify-center text-[var(--color-accent-indigo)]">
                                <Users size={20} />
                            </div>
                            <div>
                                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">Participants</p>
                                <p className="text-sm font-medium">{meeting.participants?.length || 0} people</p>
                            </div>
                        </div>
                        <div className="glass-card p-5 flex items-center gap-4">
                            <div className="w-10 h-10 rounded-lg bg-[var(--color-accent-emerald)]/10 flex items-center justify-center text-[var(--color-accent-emerald)]">
                                <ListTodo size={20} />
                            </div>
                            <div>
                                <p className="text-xs font-semibold uppercase tracking-wider text-[var(--color-text-muted)]">Action Items</p>
                                <p className="text-sm font-medium">{meeting.tasks?.length || 0} tasks</p>
                            </div>
                        </div>
                    </div>

                    {/* Summary Section */}
                    {meeting.summary && (
                        <div className="glass-card overflow-hidden">
                            <div className="p-5 border-b border-[var(--color-dark-400)] flex items-center gap-2">
                                <Info size={18} className="text-[var(--color-accent-indigo)]" />
                                <h3 className="text-sm font-bold uppercase tracking-wider text-[var(--color-text-primary)]">Key Summary</h3>
                            </div>
                            <div className="p-6">
                                <p className="text-[var(--color-text-secondary)] leading-relaxed whitespace-pre-wrap text-sm">
                                    {meeting.summary}
                                </p>
                            </div>
                        </div>
                    )}

                    {/* Detected Tasks Section */}
                    {meeting.tasks && meeting.tasks.length > 0 && (
                        <div className="glass-card overflow-hidden">
                            <div className="p-5 border-b border-[var(--color-dark-400)] flex items-center gap-2">
                                <ListTodo size={18} className="text-[var(--color-accent-emerald)]" />
                                <h3 className="text-sm font-bold uppercase tracking-wider text-[var(--color-text-primary)]">Detected Tasks</h3>
                            </div>
                            <div className="p-6 space-y-3">
                                {meeting.tasks.map(task => (
                                    <div key={task.id} className="flex items-start gap-3 p-4 rounded-xl bg-[var(--color-dark-700)] border border-[var(--color-dark-400)] hover:border-[var(--color-accent-emerald)]/30 transition-all">
                                        <div className="mt-0.5 shrink-0">
                                            {task.status === "completed" ? (
                                                <CheckCircle2 size={18} className="text-[var(--color-accent-emerald)]" />
                                            ) : (
                                                <Circle size={18} className="text-[var(--color-text-muted)]" />
                                            )}
                                        </div>
                                        <div>
                                            <p className={`text-sm font-medium ${task.status === "completed" ? "text-[var(--color-text-muted)] line-through" : "text-[var(--color-text-primary)]"}`}>
                                                {task.title}
                                            </p>
                                            <div className="flex items-center gap-3 mt-1">
                                                {task.assigned_to && (
                                                    <span className="text-[10px] px-2 py-0.5 rounded-full bg-[var(--color-dark-600)] text-[var(--color-text-muted)]">
                                                        Assignee: {task.assigned_to}
                                                    </span>
                                                )}
                                                <span className={`text-[10px] uppercase font-bold tracking-tighter ${task.status === "completed" ? "text-[var(--color-accent-emerald)]" : "text-[var(--color-accent-amber)]"}`}>
                                                    {task.status}
                                                </span>
                                            </div>
                                        </div>
                                    </div>
                                ))}
                            </div>
                        </div>
                    )}
                </div>

                {/* Right Column: Transcript Timeline */}
                <div className="space-y-4">
                    <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                            <MessageSquare size={18} className="text-[var(--color-accent-rose)]" />
                            <h3 className="text-sm font-bold uppercase tracking-wider text-[var(--color-text-primary)]">Transcript</h3>
                        </div>
                        <span className="text-[10px] font-mono text-[var(--color-text-muted)] uppercase px-2 py-1 rounded bg-[var(--color-dark-600)]">
                            {transcript.length} Segments
                        </span>
                    </div>
                    <TranscriptTimeline
                        segments={transcript}
                        currentTime={currentTime}
                        onJumpToTime={(t) => {
                            setJumpToTime(t);
                            // Reset jumpToTime after a short delay so clicking the same timestamp again works
                            setTimeout(() => setJumpToTime(null), 100);
                        }}
                    />
                </div>
            </div>

            {/* Sticky Audio Player */}
            {fullAudioUrl && (
                <AudioPlayer
                    src={fullAudioUrl}
                    onTimeUpdate={setCurrentTime}
                    jumpToTime={jumpToTime}
                />
            )}
        </div>
    );
}

export default function MeetingDetailPage() {
    return (
        <Suspense fallback={<div className="text-center py-20 text-[var(--color-text-muted)] animate-pulse">Loading meeting intelligence...</div>}>
            <MeetingDetailContent />
        </Suspense>
    );
}
