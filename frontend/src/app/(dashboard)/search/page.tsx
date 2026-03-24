"use client";

import { useState } from "react";
import { searchConversations } from "@/lib/api";

interface SearchMatch { text: string; speaker?: string; meeting_title?: string; score?: number; }
interface SearchResult { answer?: string; matches: SearchMatch[]; }

export default function SearchPage() {
    const [query, setQuery] = useState("");
    const [results, setResults] = useState<SearchResult | null>(null);
    const [loading, setLoading] = useState(false);

    async function handleSearch(e: React.FormEvent) {
        e.preventDefault();
        if (!query.trim()) return;
        setLoading(true);
        try {
            const data = await searchConversations(query.trim());
            setResults(data);
        } catch (err) {
            console.error("Search failed:", err);
        } finally {
            setLoading(false);
        }
    }

    return (
        <div className="max-w-3xl mx-auto animate-fade-in">
            <div className="mb-8">
                <h1 className="text-2xl font-bold">Ask MemoryLens</h1>
                <p className="text-[var(--color-text-secondary)] mt-1">Search across all your meetings and conversations</p>
            </div>

            {/* Search */}
            <form onSubmit={handleSearch} className="mb-8">
                <div className="glass-card p-2 flex items-center gap-2">
                    <svg width="20" height="20" fill="none" stroke="currentColor" viewBox="0 0 24 24" className="ml-3 text-[var(--color-text-muted)] shrink-0">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
                    </svg>
                    <input
                        type="text"
                        value={query}
                        onChange={(e) => setQuery(e.target.value)}
                        placeholder="What did Rahul promise last week?"
                        className="flex-1 py-3 px-2 bg-transparent text-[var(--color-text-primary)] placeholder:text-[var(--color-text-muted)] focus:outline-none"
                    />
                    <button
                        type="submit"
                        disabled={loading}
                        className="px-5 py-2.5 rounded-xl bg-[var(--color-accent-indigo)] text-white font-semibold text-sm hover:brightness-110 transition-all disabled:opacity-50 shrink-0"
                    >
                        {loading ? "Searching..." : "Search"}
                    </button>
                </div>
            </form>

            {/* Results */}
            {loading && (
                <div className="space-y-3">
                    {[1, 2, 3].map(i => <div key={i} className="skeleton h-24 w-full" />)}
                </div>
            )}

            {results && !loading && (
                <div className="space-y-4">
                    {results.answer && (
                        <div className="glass-card p-6 border-l-4 border-l-[var(--color-accent-indigo)]">
                            <h3 className="text-sm font-semibold text-[var(--color-accent-indigo)] uppercase tracking-wider mb-2">Answer</h3>
                            <p className="text-[var(--color-text-primary)] leading-relaxed">{results.answer}</p>
                        </div>
                    )}

                    {results.matches?.length > 0 ? (
                        <>
                            <h3 className="text-sm font-semibold text-[var(--color-text-secondary)] uppercase tracking-wider">
                                {results.matches.length} match{results.matches.length !== 1 ? "es" : ""} found
                            </h3>
                            <div className="space-y-3">
                                {results.matches.map((m, i) => (
                                    <div key={i} className="glass-card p-5">
                                        {m.speaker && (
                                            <span className="text-xs font-semibold text-[var(--color-accent-indigo)] mb-1 block">{m.speaker}</span>
                                        )}
                                        <p className="text-[var(--color-text-primary)]">{m.text}</p>
                                        <div className="flex items-center gap-3 mt-2 text-xs text-[var(--color-text-muted)]">
                                            {m.meeting_title && <span>From: {m.meeting_title}</span>}
                                            {m.score !== undefined && <span>Score: {(m.score * 100).toFixed(0)}%</span>}
                                        </div>
                                    </div>
                                ))}
                            </div>
                        </>
                    ) : (
                        <div className="glass-card p-8 text-center">
                            <p className="text-[var(--color-text-muted)]">No matches found for &quot;{query}&quot;</p>
                        </div>
                    )}
                </div>
            )}

            {!results && !loading && (
                <div className="text-center py-16">
                    <svg width="64" height="64" fill="none" stroke="currentColor" viewBox="0 0 24 24" className="mx-auto mb-4 text-[var(--color-dark-400)]">
                        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
                    </svg>
                    <p className="text-[var(--color-text-muted)]">Ask a question about your past conversations</p>
                    <div className="mt-4 flex flex-wrap justify-center gap-2">
                        {["What did Rahul promise?", "Security audit status", "Tasks assigned to Priya"].map(q => (
                            <button
                                key={q}
                                onClick={() => { setQuery(q); }}
                                className="px-3 py-1.5 rounded-full text-sm badge-indigo hover:brightness-110 transition-all cursor-pointer"
                            >
                                {q}
                            </button>
                        ))}
                    </div>
                </div>
            )}
        </div>
    );
}
