"use client";

import { useState, useMemo } from "react";
import { Search, Clock } from "lucide-react";

interface Segment {
    speaker: string;
    text: string;
    timestamp_start: number;
    timestamp_end: number;
}

interface TranscriptTimelineProps {
    segments: Segment[];
    currentTime: number;
    onJumpToTime: (time: number) => void;
}

export default function TranscriptTimeline({ segments, currentTime, onJumpToTime }: TranscriptTimelineProps) {
    const [searchQuery, setSearchQuery] = useState("");

    const speakerColors: Record<string, string> = {
        "Yash": "var(--color-accent-indigo)",
        "Rahul": "var(--color-accent-emerald)",
        "Priya": "var(--color-accent-rose)",
        "Alex": "var(--color-accent-amber)",
    };

    const getSpeakerColor = (speaker: string) => {
        return speakerColors[speaker] || "var(--color-text-muted)";
    };

    const formatTime = (time: number) => {
        const mins = Math.floor(time / 60);
        const secs = Math.floor(time % 60);
        return `${mins}:${secs.toString().padStart(2, "0")}`;
    };

    const filteredSegments = useMemo(() => {
        if (!searchQuery.trim()) return segments;
        const query = searchQuery.toLowerCase();
        return segments.filter(seg =>
            seg.text.toLowerCase().includes(query) ||
            seg.speaker.toLowerCase().includes(query)
        );
    }, [segments, searchQuery]);

    const activeSegmentIndex = useMemo(() => {
        return segments.findIndex(seg => currentTime >= seg.timestamp_start && currentTime <= seg.timestamp_end);
    }, [segments, currentTime]);

    return (
        <div className="glass-card flex flex-col h-[600px] overflow-hidden">
            {/* Search Header */}
            <div className="p-4 border-b border-[var(--color-dark-400)] flex items-center gap-3">
                <Search size={18} className="text-[var(--color-text-muted)]" />
                <input
                    type="text"
                    placeholder="Search transcript..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="flex-1 bg-transparent border-none outline-none text-sm text-[var(--color-text-primary)] placeholder:text-[var(--color-text-muted)]"
                />
            </div>

            {/* Timeline */}
            <div className="flex-1 overflow-y-auto p-4 space-y-4 custom-scrollbar">
                {filteredSegments.length === 0 ? (
                    <div className="text-center py-10 text-[var(--color-text-muted)] italic">
                        {searchQuery ? "No matches found." : "No transcript available."}
                    </div>
                ) : (
                    filteredSegments.map((seg, i) => {
                        const originalIndex = segments.indexOf(seg);
                        const isActive = activeSegmentIndex === originalIndex;

                        return (
                            <div
                                key={originalIndex}
                                className={`group flex gap-4 p-3 rounded-xl transition-all duration-300 cursor-pointer border-l-2 ${isActive
                                    ? "bg-[var(--color-dark-600)] border-[var(--color-accent-indigo)] shadow-lg shadow-indigo-500/5 translate-x-1"
                                    : "border-transparent hover:bg-[var(--color-dark-700)]"
                                    }`}
                                onClick={() => onJumpToTime(seg.timestamp_start)}
                            >
                                <div className="shrink-0 flex flex-col items-center gap-1 group-hover:scale-105 transition-transform">
                                    <div
                                        className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold border-2"
                                        style={{
                                            borderColor: getSpeakerColor(seg.speaker),
                                            color: getSpeakerColor(seg.speaker),
                                            backgroundColor: isActive ? `${getSpeakerColor(seg.speaker)}10` : 'transparent'
                                        }}
                                    >
                                        {seg.speaker[0]}
                                    </div>
                                    <span className="text-[10px] font-mono text-[var(--color-text-muted)]">
                                        {formatTime(seg.timestamp_start)}
                                    </span>
                                </div>

                                <div className="flex-1">
                                    <div className="flex justify-between items-start mb-1">
                                        <span
                                            className="text-sm font-semibold tracking-tight"
                                            style={{ color: getSpeakerColor(seg.speaker) }}
                                        >
                                            {seg.speaker}
                                        </span>
                                        <button className="opacity-0 group-hover:opacity-100 p-1 text-[var(--color-text-muted)] hover:text-[var(--color-text-primary)] transition-all">
                                            <Clock size={14} />
                                        </button>
                                    </div>
                                    <p className={`text-sm leading-relaxed transition-colors ${isActive ? "text-[var(--color-text-primary)]" : "text-[var(--color-text-secondary)]"
                                        }`}>
                                        {seg.text}
                                    </p>
                                </div>
                            </div>
                        );
                    })
                )}
            </div>
        </div>
    );
}
