/**
 * MemoryLens Desktop — Electron Main Process
 * 
 * Creates a BrowserWindow that loads the Next.js frontend.
 * In development, points to http://localhost:3000.
 * In production, loads the exported static build.
 */

const { app, BrowserWindow, shell, protocol } = require("electron");
const path = require("path");
const { spawn } = require("child_process");
const fs = require("fs");

const isDev = !app.isPackaged;

// Global error logging
const startupLogPath = path.join(app.getPath("home"), "memorylens-startup.log");
const startupLog = (msg) => {
    fs.appendFileSync(startupLogPath, `[${new Date().toISOString()}] ${msg}\n`);
};

process.on("uncaughtException", (err) => {
    startupLog(`UNCAUGHT EXCEPTION: ${err.stack || err.message}`);
    process.exit(1);
});

process.on("unhandledRejection", (reason) => {
    startupLog(`UNHANDLED REJECTION: ${reason}`);
});

startupLog("App starting...");

// Register the custom protocol as privileged
// This allows fetch/XHR and other standard browser features to work correctly
if (!isDev) {
    try {
        protocol.registerSchemesAsPrivileged([
            { scheme: "app", privileges: { standard: true, secure: true, supportFetchAPI: true } }
        ]);
        startupLog("Protocols registered");
    } catch (e) {
        startupLog(`Protocol Registry Error: ${e.message}`);
    }
}

let mainWindow;
let backendProcess = null;

const net = require("net");

function startBackend() {
    // Check if port 8000 is already in use
    const server = net.createServer();
    server.once('error', (err) => {
        if (err.code === 'EADDRINUSE') {
            startupLog("Backend port 8000 already in use, assuming it's already running.");
        } else {
            startupLog(`Error checking port 8000: ${err.message}`);
        }
    });

    server.once('listening', () => {
        server.close(() => {
            startupLog("Port 8000 is free, starting backend...");

            const logPath = path.join(app.getPath("userData"), "backend.log");
            const logStream = fs.createWriteStream(logPath, { flags: 'a' });

            let backendPath;
            let spawnCmd;
            let spawnArgs = [];
            let spawnCwd;

            if (isDev) {
                // Derive project root: electron/ is one level below project root
                const projectRoot = path.join(__dirname, "..");
                spawnCwd = projectRoot;
                backendPath = path.join(projectRoot, "memorylens", "scripts", "run_agent.py");
                spawnArgs = [backendPath];

                // Try to find the right python executable
                // On Windows, 'python' may not be in PATH when launched from Electron
                // We try 'python', then 'py' (Windows Python Launcher), then 'python3'
                spawnCmd = "python";
            } else {
                spawnCwd = process.resourcesPath;
                backendPath = path.join(process.resourcesPath, "memorylens-backend.exe");
                spawnCmd = backendPath;
            }

            startupLog(`Spawning backend: ${spawnCmd} ${spawnArgs.join(" ")} [cwd: ${spawnCwd}]`);

            const spawnOptions = {
                windowsHide: true,
                detached: false,
                cwd: spawnCwd,
                env: { ...process.env, PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8" },
            };

            const trySpawn = (cmd) => {
                startupLog(`Trying to spawn with: ${cmd}`);
                try {
                    const proc = spawn(cmd, spawnArgs, spawnOptions);

                    proc.stdout.on('data', (data) => {
                        logStream.write(`STDOUT: ${data}`);
                    });

                    proc.stderr.on('data', (data) => {
                        logStream.write(`STDERR: ${data}`);
                    });

                    proc.on('error', (err) => {
                        logStream.write(`ERROR: ${err.message}\n`);
                        startupLog(`Backend spawn error with ${cmd}: ${err.message}`);

                        // If 'python' fails, try 'py' (Windows Launcher), then 'python3'
                        if (isDev && cmd === "python") {
                            startupLog("Retrying with 'py' (Windows Python Launcher)...");
                            backendProcess = trySpawn("py");
                        } else if (isDev && cmd === "py") {
                            startupLog("Retrying with 'python3'...");
                            backendProcess = trySpawn("python3");
                        }
                    });

                    proc.on('close', (code) => {
                        logStream.write(`Backend exited with code ${code}\n`);
                        startupLog(`Backend closed with code ${code}`);
                        backendProcess = null;
                    });

                    return proc;
                } catch (e) {
                    logStream.write(`SPAWN EXCEPTION: ${e.message}\n`);
                    startupLog(`Backend spawn exception: ${e.message}`);
                    return null;
                }
            };

            backendProcess = trySpawn(spawnCmd);
        });
    });

    server.listen(8000, '127.0.0.1');
}

function setupProtocol() {
    if (isDev) return;

    try {
        // The root directory where Next.js 'out' files are stored
        const bundleRoot = path.join(process.resourcesPath, "frontend-out");
        startupLog(`Setting up protocol, bundle root: ${bundleRoot}`);

        protocol.handle("app", async (request) => {
            try {
                const url = new URL(request.url);
                let filePath = url.pathname;

                if (filePath.startsWith("/")) {
                    filePath = filePath.substring(1);
                }

                if (!filePath || filePath === "") {
                    filePath = "index.html";
                }

                let absolutePath;

                const isRecording = filePath.startsWith("recordings/");
                if (isRecording) {
                    const appData = process.env.APPDATA || (process.platform === 'darwin' ? process.env.HOME + '/Library/Application Support' : process.env.HOME + '/.config');
                    const recordingsBase = path.join(appData, "MemoryLens", "recordings");
                    const fileName = filePath.replace("recordings/", "");
                    absolutePath = path.normalize(path.join(recordingsBase, fileName));
                } else {
                    absolutePath = path.normalize(path.join(bundleRoot, filePath));
                }

                if (fs.existsSync(absolutePath) && fs.statSync(absolutePath).isDirectory()) {
                    absolutePath = path.join(absolutePath, "index.html");
                }

                if (fs.existsSync(absolutePath) && fs.statSync(absolutePath).isFile()) {
                    const content = fs.readFileSync(absolutePath);
                    return new Response(content, {
                        headers: { 'content-type': getMimeType(absolutePath) }
                    });
                }

                startupLog(`File Not Found in Protocol: ${filePath} (tried ${absolutePath})`);
                return new Response(`Not Found: ${filePath}`, { status: 404 });
            } catch (err) {
                startupLog(`Protocol Handling Internal Error: ${err.message}`);
                return new Response(`Error: ${err.message}`, { status: 500 });
            }
        });
        startupLog("Protocol setup complete");
    } catch (e) {
        startupLog(`Protocol Setup Exception: ${e.message}`);
    }
}

function getMimeType(filePath) {
    const ext = path.extname(filePath).toLowerCase();
    const mimes = {
        ".html": "text/html",
        ".js": "text/javascript",
        ".css": "text/css",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".gif": "image/gif",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".woff2": "font/woff2",
        ".json": "application/json",
        ".wav": "audio/wav",
        ".mp3": "audio/mpeg"
    };
    return mimes[ext] || "application/octet-stream";
}

function createWindow() {
    try {
        const iconPath = isDev
            ? path.join(__dirname, "assets", "icon.png")
            : path.join(process.resourcesPath, "assets", "icon.png");

        mainWindow = new BrowserWindow({
            width: 1400,
            height: 900,
            minWidth: 1024,
            minHeight: 700,
            title: "MemoryLens",
            backgroundColor: "#0a0a0f",
            titleBarStyle: "hiddenInset",
            icon: iconPath,
            webPreferences: {
                preload: path.join(__dirname, "preload.js"),
                nodeIntegration: false,
                contextIsolation: true,
            },
        });

        if (isDev) {
            mainWindow.loadURL("http://localhost:3000");
        } else {
            mainWindow.loadURL("app://app/index.html");
        }

        mainWindow.webContents.on("did-fail-load", (event, errorCode, errorDescription, validatedURL) => {
            startupLog(`LOAD FAILURE: ${errorCode} - ${errorDescription} for ${validatedURL}`);
        });

        mainWindow.on("closed", () => {
            mainWindow = null;
        });
        startupLog("Window created");
    } catch (e) {
        startupLog(`Create Window Error: ${e.message}`);
    }
}

app.whenReady().then(() => {
    startupLog("App Ready");
    setupProtocol();
    startBackend();
    createWindow();
}).catch(err => {
    startupLog(`app.ready Catch: ${err.message}`);
});

app.on("window-all-closed", () => {
    if (backendProcess) {
        backendProcess.kill();
    }
    if (process.platform !== "darwin") {
        app.quit();
    }
});

app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) {
        createWindow();
    }
});


app.on('quit', () => {
    if (backendProcess) {
        startupLog('Killing backend process on app quit');
        backendProcess.kill();
    }
});
