"use client";

import { useAuth } from "@/lib/auth";

export default function SettingsPage() {
    const { user, logout } = useAuth();

    return (
        <div className="max-w-2xl mx-auto animate-fade-in">
            <div className="mb-8">
                <h1 className="text-2xl font-bold">Settings</h1>
                <p className="text-[var(--color-text-secondary)] mt-1">Manage your account and preferences</p>
            </div>

            {/* Profile */}
            <div className="glass-card p-6 mb-6">
                <h3 className="text-sm font-semibold text-[var(--color-text-secondary)] uppercase tracking-wider mb-4">Profile</h3>
                <div className="flex items-center gap-5">
                    <div className="w-16 h-16 rounded-2xl bg-gradient-to-br from-[#ff6b6b] to-[#ff8e53] flex items-center justify-center text-white text-2xl font-bold">
                        {user?.name?.[0]?.toUpperCase() || "U"}
                    </div>
                    <div>
                        <h2 className="text-xl font-bold">{user?.name}</h2>
                        <p className="text-[var(--color-text-secondary)]">{user?.email}</p>
                    </div>
                </div>
            </div>

            {/* API Info */}
            <div className="glass-card p-6 mb-6">
                <h3 className="text-sm font-semibold text-[var(--color-text-secondary)] uppercase tracking-wider mb-4">Connection</h3>
                <div className="space-y-3">
                    <div className="flex items-center justify-between">
                        <span className="text-sm text-[var(--color-text-secondary)]">Backend API</span>
                        <span className="text-sm font-mono text-[var(--color-text-primary)]">http://127.0.0.1:8000</span>
                    </div>
                    <div className="flex items-center justify-between">
                        <span className="text-sm text-[var(--color-text-secondary)]">Status</span>
                        <span className="flex items-center gap-2 text-sm">
                            <span className="w-2 h-2 rounded-full bg-[var(--color-accent-emerald)]" />
                            Connected
                        </span>
                    </div>
                </div>
            </div>

            {/* About */}
            <div className="glass-card p-6 mb-6">
                <h3 className="text-sm font-semibold text-[var(--color-text-secondary)] uppercase tracking-wider mb-4">About</h3>
                <div className="space-y-3">
                    <div className="flex items-center justify-between">
                        <span className="text-sm text-[var(--color-text-secondary)]">Version</span>
                        <span className="text-sm text-[var(--color-text-primary)]">0.2.0 — SaaS Edition</span>
                    </div>
                    <div className="flex items-center justify-between">
                        <span className="text-sm text-[var(--color-text-secondary)]">Stack</span>
                        <span className="text-sm text-[var(--color-text-primary)]">Next.js + FastAPI + SQLite</span>
                    </div>
                </div>
            </div>

            {/* Sign out */}
            <button
                onClick={logout}
                className="w-full py-3 rounded-xl border border-[var(--color-accent-rose)] text-[var(--color-accent-rose)] font-semibold hover:bg-[var(--color-accent-rose-glow)] transition-all"
            >
                Sign Out
            </button>
        </div>
    );
}
