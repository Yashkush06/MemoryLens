"use client";

import { useState, useEffect } from "react";
import { fetchModelsStatus, startModelDownload } from "@/lib/api";

export default function SetupScreen({ onComplete }: { onComplete: () => void }) {
    const [status, setStatus] = useState<any>(null);
    const [error, setError] = useState<string | null>(null);
    const [isStarting, setIsStarting] = useState(false);

    useEffect(() => {
        const checkStatus = async () => {
            try {
                const s = await fetchModelsStatus();
                setStatus(s);
                setError(null);
                // If it's now downloading or present, we're no longer in the "starting" phase
                if (s.is_downloading || s.present) {
                    setIsStarting(false);
                }
                if (s.present && !s.is_downloading) {
                    onComplete();
                }
            } catch (err: any) {
                console.error("Failed to check model status:", err);
                setError("Backend server unreachable. Please ensure the backend is running on port 8000.");
            }
        };

        checkStatus();
        const interval = setInterval(checkStatus, 3000);
        return () => clearInterval(interval);
    }, [onComplete]);

    const handleDownload = async () => {
        if (isStarting) return;
        
        setIsStarting(true);
        try {
            setError(null);
            await startModelDownload();
            // We don't set isStarting(false) here because we want the interval
            // to pick up the is_downloading status first for a smooth transition.
        } catch (err: any) {
            setError(err.message || "Failed to start download");
            setIsStarting(false);
        }
    };

    if (!status) {
        return (
            <div className="fixed inset-0 z-[100] bg-[var(--color-dark-900)] flex items-center justify-center p-6 text-center pointer-events-auto">
                <div className="space-y-6 max-w-sm">
                    {error ? (
                        <>
                            <div className="w-16 h-16 rounded-full bg-[var(--color-accent-rose-glow)] flex items-center justify-center mx-auto text-[var(--color-accent-rose)]">
                                <svg width="32" height="32" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                                </svg>
                            </div>
                            <h2 className="text-xl font-bold">Backend Unreachable</h2>
                            <p className="text-sm text-[var(--color-text-secondary)]">{error}</p>
                            <button
                                type="button"
                                onClick={() => window.location.reload()}
                                className="px-6 py-2 rounded-xl bg-[var(--color-dark-700)] text-sm font-medium hover:bg-[var(--color-dark-600)] transition-all cursor-pointer"
                            >
                                Retry Connection
                            </button>
                        </>
                    ) : (
                        <div className="w-10 h-10 rounded-full border-2 border-[var(--color-accent-indigo)] border-t-transparent animate-spin mx-auto" />
                    )}
                </div>
            </div>
        );
    }

    return (
        <div className="fixed inset-0 z-[100] bg-[var(--color-dark-900)] flex items-center justify-center p-6 animate-fade-in pointer-events-auto">
            <div className="w-full max-w-lg glass-card p-10 text-center space-y-8 pointer-events-auto">
                <div className="space-y-3">
                    <div className="w-16 h-16 rounded-2xl bg-[var(--color-accent-indigo-glow)] flex items-center justify-center mx-auto mb-6">
                        <svg width="32" height="32" fill="none" stroke="currentColor" viewBox="0 0 24 24" className="text-[var(--color-accent-indigo)]">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
                        </svg>
                    </div>
                    <h1 className="text-3xl font-bold tracking-tight">Completing Setup</h1>
                    <p className="text-[var(--color-text-secondary)] text-lg">
                        MemoryLens needs to download a small AI model (~150MB) for local transcription.
                    </p>
                </div>

                {status.is_downloading ? (
                    <div className="space-y-4">
                        <div className="h-2 w-full bg-[var(--color-dark-700)] rounded-full overflow-hidden">
                            <div
                                className="h-full bg-[var(--color-accent-indigo)] transition-all duration-1000 ease-linear"
                                style={{ width: `${Math.max(5, status.progress * 100)}%` }}
                            />
                        </div>
                        <p className="text-sm font-medium text-[var(--color-accent-indigo)] animate-pulse flex justify-between">
                            <span>Downloading Whisper {status.model_size} model...</span>
                            <span>{Math.round(status.progress * 100)}%</span>
                        </p>
                        <p className="text-xs text-[var(--color-text-muted)]">
                            This usually takes 1-3 minutes depending on your connection.
                        </p>
                    </div>
                ) : (
                    <div className="space-y-4">
                        {(error || status?.error) && (
                            <div className="p-3 rounded-xl bg-[var(--color-accent-rose-glow)] text-[var(--color-accent-rose)] text-sm">
                                {error || status.error}
                            </div>
                        )}
                        <button
                            type="button"
                            onClick={handleDownload}
                            disabled={isStarting}
                            className={`w-full py-4 rounded-xl text-white font-semibold text-lg transition-all shadow-lg flex items-center justify-center space-x-2
                                ${isStarting 
                                    ? "bg-[var(--color-dark-600)] cursor-not-allowed" 
                                    : "bg-[var(--color-accent-indigo)] hover:brightness-110 cursor-pointer shadow-[var(--color-accent-indigo-glow)]"
                                }`}
                        >
                            {isStarting ? (
                                <>
                                    <div className="w-5 h-5 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                                    <span>Starting Download...</span>
                                </>
                            ) : (
                                "Download & Start"
                            )}
                        </button>
                        <p className="text-xs text-[var(--color-text-muted)]">
                            The model will be stored locally in your AppData folder.
                        </p>
                    </div>
                )}
            </div>
        </div>
    );
}
