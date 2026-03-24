"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { fetchMeetings } from "@/lib/api";

interface Meeting { id: number; title: string | null; date: string; status: string; participants?: string[] | null; summary?: string | null; }

export default function MeetingsPage() {
    const [meetings, setMeetings] = useState<Meeting[]>([]);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        fetchMeetings(50).then(setMeetings).catch(console.error).finally(() => setLoading(false));
    }, []);

    return (
        <div className="max-w-5xl mx-auto animate-fade-in">
            <div className="flex items-center justify-between mb-8">
                <div>
                    <h1 className="text-2xl font-bold">Meetings</h1>
                    <p className="text-[var(--color-text-secondary)] mt-1">All your recorded conversations</p>
                </div>
            </div>

            {loading ? (
                <div className="space-y-3">
                    {[1, 2, 3, 4, 5].map(i => <div key={i} className="skeleton h-20 w-full" />)}
                </div>
            ) : meetings.length === 0 ? (
                <div className="glass-card p-12 text-center">
                    <svg width="48" height="48" fill="none" stroke="currentColor" viewBox="0 0 24 24" className="mx-auto mb-4 text-[var(--color-text-muted)]">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
                    </svg>
                    <h3 className="text-lg font-semibold mb-2">No meetings yet</h3>
                    <p className="text-[var(--color-text-muted)]">Record your first meeting to get started.</p>
                </div>
            ) : (
                <div className="space-y-3">
                    {meetings.map(m => (
                        <Link
                            key={m.id}
                            href={`/meetings/detail?id=${m.id}`}
                            className="glass-card p-5 flex items-center gap-4 group block"
                        >
                            <div className="w-12 h-12 rounded-xl bg-gradient-to-br from-[var(--color-accent-indigo)] to-[#818cf8] flex items-center justify-center text-white font-bold shrink-0">
                                {(m.title || "M").substring(0, 2).toUpperCase()}
                            </div>
                            <div className="flex-1 min-w-0">
                                <h3 className="font-semibold truncate group-hover:text-[var(--color-accent-indigo)] transition-colors">{m.title || "Untitled Meeting"}</h3>
                                <div className="flex items-center gap-3 mt-1">
                                    <span className="text-sm text-[var(--color-text-muted)]">
                                        {m.date ? new Date(m.date).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : ""}
                                    </span>
                                    {m.participants && m.participants.length > 0 && (
                                        <span className="text-sm text-[var(--color-text-muted)]">
                                            • {m.participants.length} participant{m.participants.length !== 1 ? "s" : ""}
                                        </span>
                                    )}
                                </div>
                                {m.summary && <p className="text-sm text-[var(--color-text-secondary)] mt-2 line-clamp-2">{m.summary}</p>}
                            </div>
                            <span className={`text-xs font-semibold px-3 py-1.5 rounded-full shrink-0 ${m.status === "completed" ? "badge-emerald" : m.status === "failed" ? "badge-rose" : "badge-amber"
                                }`}>
                                {m.status}
                            </span>
                        </Link>
                    ))}
                </div>
            )}
        </div>
    );
}
