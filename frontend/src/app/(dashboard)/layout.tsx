"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";
import Sidebar from "@/components/Sidebar";
import SetupScreen from "@/components/SetupScreen";
import { useState } from "react";

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
    const { user, isLoading } = useAuth();
    const router = useRouter();
    const [isSetupComplete, setIsSetupComplete] = useState(false);

    useEffect(() => {
        if (!isLoading && !user) {
            router.replace("/login");
        }
    }, [user, isLoading, router]);

    if (isLoading) {
        return (
            <div className="h-screen flex items-center justify-center">
                <div className="w-10 h-10 rounded-full border-2 border-[var(--color-accent-indigo)] border-t-transparent animate-spin" />
            </div>
        );
    }

    if (!user) return null;

    if (!isSetupComplete) {
        return <SetupScreen onComplete={() => setIsSetupComplete(true)} />;
    }

    return (
        <div className="flex h-screen overflow-hidden">
            <Sidebar />
            <main className="flex-1 overflow-y-auto p-6">
                {children}
            </main>
        </div>
    );
}
