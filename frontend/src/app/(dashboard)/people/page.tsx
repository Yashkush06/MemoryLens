"use client";

import { useEffect, useState } from "react";
import { fetchPeople } from "@/lib/api";

interface Person { id: number; name: string; email: string | null; }

export default function PeoplePage() {
    const [people, setPeople] = useState<Person[]>([]);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        fetchPeople().then(setPeople).catch(console.error).finally(() => setLoading(false));
    }, []);

    const colors = [
        "from-[var(--color-accent-indigo)] to-[#818cf8]",
        "from-[var(--color-accent-emerald)] to-[#34d399]",
        "from-[var(--color-accent-rose)] to-[#fb7185]",
        "from-[var(--color-accent-amber)] to-[#fbbf24]",
        "from-[#8b5cf6] to-[#a78bfa]",
        "from-[#06b6d4] to-[#22d3ee]",
    ];

    return (
        <div className="max-w-5xl mx-auto animate-fade-in">
            <div className="mb-8">
                <h1 className="text-2xl font-bold">People</h1>
                <p className="text-[var(--color-text-secondary)] mt-1">{people.length} contact{people.length !== 1 ? "s" : ""} in your memory</p>
            </div>

            {loading ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                    {[1, 2, 3, 4, 5, 6].map(i => <div key={i} className="skeleton h-32" />)}
                </div>
            ) : people.length === 0 ? (
                <div className="glass-card p-12 text-center">
                    <svg width="48" height="48" fill="none" stroke="currentColor" viewBox="0 0 24 24" className="mx-auto mb-4 text-[var(--color-text-muted)]">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z" />
                    </svg>
                    <h3 className="text-lg font-semibold mb-2">No people yet</h3>
                    <p className="text-[var(--color-text-muted)]">People from your meetings will appear here.</p>
                </div>
            ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
                    {people.map((p, i) => (
                        <div key={p.id} className="glass-card p-5 flex items-center gap-4 group cursor-pointer">
                            <div className={`w-12 h-12 rounded-xl bg-gradient-to-br ${colors[i % colors.length]} flex items-center justify-center text-white font-bold text-lg shrink-0`}>
                                {p.name[0]?.toUpperCase()}
                            </div>
                            <div className="min-w-0">
                                <h3 className="font-semibold truncate group-hover:text-[var(--color-accent-indigo)] transition-colors">{p.name}</h3>
                                {p.email && <p className="text-sm text-[var(--color-text-muted)] truncate">{p.email}</p>}
                            </div>
                        </div>
                    ))}
                </div>
            )}
        </div>
    );
}
