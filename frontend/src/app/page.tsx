"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/auth";

export default function Home() {
  const { user, isLoading } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading) {
      router.replace(user ? "/dashboard" : "/login");
    }
  }, [user, isLoading, router]);

  return (
    <div className="h-screen flex items-center justify-center auth-gradient">
      <div className="w-10 h-10 rounded-full border-2 border-[var(--color-accent-indigo)] border-t-transparent animate-spin" />
    </div>
  );
}
