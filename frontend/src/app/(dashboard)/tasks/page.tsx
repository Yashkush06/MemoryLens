"use client";

import { useEffect, useState } from "react";
import { fetchTasks, toggleTaskStatus } from "@/lib/api";

interface Task { id: number; title: string; assigned_by: string | null; assigned_to: string | null; deadline: string | null; status: string; meeting_id: number | null; }

export default function TasksPage() {
    const [tasks, setTasks] = useState<Task[]>([]);
    const [loading, setLoading] = useState(true);
    const [filter, setFilter] = useState<string>("all");

    useEffect(() => {
        fetchTasks(undefined, 100).then(setTasks).catch(console.error).finally(() => setLoading(false));
    }, []);

    const filtered = filter === "all" ? tasks : tasks.filter(t => t.status === filter);
    const pending = tasks.filter(t => t.status === "pending").length;
    const completed = tasks.filter(t => t.status === "completed").length;

    async function handleToggle(taskId: number) {
        try {
            const result = await toggleTaskStatus(taskId);
            setTasks(prev => prev.map(t => t.id === taskId ? { ...t, status: result.status } : t));
        } catch (err) {
            console.error("Failed to toggle task:", err);
        }
    }

    return (
        <div className="max-w-4xl mx-auto animate-fade-in">
            <div className="flex items-center justify-between mb-8">
                <div>
                    <h1 className="text-2xl font-bold">Tasks</h1>
                    <p className="text-[var(--color-text-secondary)] mt-1">
                        {pending} pending • {completed} completed
                    </p>
                </div>
            </div>

            {/* Filter tabs */}
            <div className="flex gap-2 mb-6">
                {["all", "pending", "completed"].map(f => (
                    <button
                        key={f}
                        onClick={() => setFilter(f)}
                        className={`px-4 py-2 rounded-xl text-sm font-medium transition-all ${filter === f
                                ? "bg-[var(--color-accent-indigo-glow)] text-[var(--color-accent-indigo)]"
                                : "text-[var(--color-text-secondary)] hover:bg-[var(--color-glass-hover)]"
                            }`}
                    >
                        {f.charAt(0).toUpperCase() + f.slice(1)}
                    </button>
                ))}
            </div>

            {loading ? (
                <div className="space-y-3">
                    {[1, 2, 3, 4, 5].map(i => <div key={i} className="skeleton h-16 w-full" />)}
                </div>
            ) : filtered.length === 0 ? (
                <div className="glass-card p-12 text-center">
                    <p className="text-[var(--color-text-muted)]">No {filter !== "all" ? filter : ""} tasks found.</p>
                </div>
            ) : (
                <div className="space-y-2">
                    {filtered.map(t => (
                        <div key={t.id} className="glass-card p-5 flex items-start gap-4">
                            <button
                                onClick={() => handleToggle(t.id)}
                                className={`mt-0.5 w-6 h-6 rounded-lg border-2 shrink-0 flex items-center justify-center transition-all ${t.status === "completed"
                                        ? "border-[var(--color-accent-emerald)] bg-[var(--color-accent-emerald)]"
                                        : "border-[var(--color-dark-400)] hover:border-[var(--color-accent-indigo)]"
                                    }`}
                            >
                                {t.status === "completed" && (
                                    <svg width="14" height="14" fill="none" stroke="white" strokeWidth={3} viewBox="0 0 24 24">
                                        <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                                    </svg>
                                )}
                            </button>
                            <div className="flex-1 min-w-0">
                                <p className={`font-medium ${t.status === "completed" ? "line-through opacity-50" : ""}`}>{t.title}</p>
                                <div className="flex items-center gap-3 mt-1.5 text-sm text-[var(--color-text-muted)]">
                                    {t.assigned_by && <span>Assigned by <strong className="text-[var(--color-text-secondary)]">{t.assigned_by}</strong></span>}
                                    {t.assigned_to && <span>→ <strong className="text-[var(--color-text-secondary)]">{t.assigned_to}</strong></span>}
                                    {t.deadline && <span className="badge-amber px-2 py-0.5 rounded-full text-xs">Due: {t.deadline}</span>}
                                </div>
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
