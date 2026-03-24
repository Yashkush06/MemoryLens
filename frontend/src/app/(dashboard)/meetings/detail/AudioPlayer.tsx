"use client";

import { useEffect, useRef, useState } from "react";
import { Play, Pause, RotateCcw, Volume2, VolumeX } from "lucide-react";

interface AudioPlayerProps {
    src: string;
    onTimeUpdate?: (time: number) => void;
    jumpToTime?: number | null;
}

export default function AudioPlayer({ src, onTimeUpdate, jumpToTime }: AudioPlayerProps) {
    const audioRef = useRef<HTMLAudioElement>(null);
    const [isPlaying, setIsPlaying] = useState(false);
    const [currentTime, setCurrentTime] = useState(0);
    const [duration, setDuration] = useState(0);
    const [isMuted, setIsMuted] = useState(false);
    const [volume, setVolume] = useState(1);

    useEffect(() => {
        if (jumpToTime !== null && jumpToTime !== undefined && audioRef.current) {
            audioRef.current.currentTime = jumpToTime;
            if (!isPlaying) {
                audioRef.current.play();
                setIsPlaying(true);
            }
        }
    }, [jumpToTime]);

    const togglePlay = () => {
        if (audioRef.current) {
            if (isPlaying) {
                audioRef.current.pause();
            } else {
                audioRef.current.play();
            }
            setIsPlaying(!isPlaying);
        }
    };

    const handleTimeUpdate = () => {
        if (audioRef.current) {
            const time = audioRef.current.currentTime;
            setCurrentTime(time);
            onTimeUpdate?.(time);
        }
    };

    const handleLoadedMetadata = () => {
        if (audioRef.current) {
            setDuration(audioRef.current.duration);
        }
    };

    const handleSeek = (e: React.ChangeEvent<HTMLInputElement>) => {
        const time = parseFloat(e.target.value);
        if (audioRef.current) {
            audioRef.current.currentTime = time;
            setCurrentTime(time);
        }
    };

    const formatTime = (time: number) => {
        const mins = Math.floor(time / 60);
        const secs = Math.floor(time % 60);
        return `${mins}:${secs.toString().padStart(2, "0")}`;
    };

    return (
        <div className="glass-card p-4 flex flex-col gap-3 sticky bottom-4 z-10 backdrop-blur-xl border-t border-[var(--color-dark-400)]">
            <audio
                ref={audioRef}
                src={src}
                onTimeUpdate={handleTimeUpdate}
                onLoadedMetadata={handleLoadedMetadata}
                onPause={() => setIsPlaying(false)}
                onPlay={() => setIsPlaying(true)}
                muted={isMuted}
            />

            <div className="flex items-center gap-4">
                <button
                    onClick={togglePlay}
                    className="p-3 rounded-full bg-[var(--color-accent-indigo)] text-white hover:scale-105 transition-transform shadow-lg shadow-indigo-500/20"
                >
                    {isPlaying ? <Pause size={20} fill="currentColor" /> : <Play size={20} className="ml-0.5" fill="currentColor" />}
                </button>

                <div className="flex-1 flex flex-col gap-1">
                    <div className="flex justify-between text-xs font-mono text-[var(--color-text-muted)]">
                        <span>{formatTime(currentTime)}</span>
                        <span>{formatTime(duration)}</span>
                    </div>
                    <input
                        type="range"
                        min="0"
                        max={duration || 0}
                        step="0.1"
                        value={currentTime}
                        onChange={handleSeek}
                        className="w-full h-1.5 bg-[var(--color-dark-600)] rounded-lg appearance-none cursor-pointer accent-[var(--color-accent-indigo)]"
                    />
                </div>

                <div className="flex items-center gap-2 group relative">
                    <button
                        onClick={() => setIsMuted(!isMuted)}
                        className="p-2 rounded-lg hover:bg-[var(--color-dark-600)] transition-colors text-[var(--color-text-secondary)]"
                    >
                        {isMuted || volume === 0 ? <VolumeX size={18} /> : <Volume2 size={18} />}
                    </button>
                    <div className="hidden group-hover:block absolute bottom-full left-1/2 -translate-x-1/2 mb-2 p-2 bg-[var(--color-dark-700)] rounded-lg border border-[var(--color-dark-400)]">
                        <input
                            type="range"
                            min="0"
                            max="1"
                            step="0.01"
                            value={volume}
                            onChange={(e) => {
                                const v = parseFloat(e.target.value);
                                setVolume(v);
                                if (audioRef.current) audioRef.current.volume = v;
                                setIsMuted(v === 0);
                            }}
                            className="h-20 appearance-none bg-[var(--color-dark-600)] rounded-full accent-[var(--color-accent-indigo)]"
                            style={{ writingMode: "bt-lr" as any }}
                        />
                    </div>
                </div>
            </div>
        </div>
    );
}
