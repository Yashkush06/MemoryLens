/**
 * MemoryLens Desktop — Preload Script
 * 
 * Runs in a privileged context before the renderer process.
 * Exposes a safe API via contextBridge for desktop-specific features.
 */

const { contextBridge } = require("electron");

contextBridge.exposeInMainWorld("memorylens", {
    platform: process.platform,
    isDesktop: true,
    version: require("./package.json").version,
});
