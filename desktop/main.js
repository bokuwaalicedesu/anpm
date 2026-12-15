const { app, BrowserWindow, ipcMain, Menu, shell } = require("electron");
const { spawn } = require("child_process");
const http = require("http");
const path = require("path");
const fs = require("fs");

const PORT = Number(process.env.ANPM_WEB_PORT || 18770);
const BASE_URL = `http://127.0.0.1:${PORT}`;
const WSL_REPO = process.env.ANPM_WSL_REPO || "/home/david/projects/anpm";
const ICON_PATH = resolveIconPath();

let mainWindow = null;
let cortexWindow = null;
let backendProc = null;
let ownsBackend = false;

app.setAppUserModelId("ai.anpm.research.console");
app.setName("ANPM Research Console");

function resolveIconPath() {
  const candidates = [
    path.join(__dirname, "assets", "anpm-icon.ico"),
    path.join(__dirname, "assets", "anpm-icon-256.png"),
    path.join(__dirname, "..", "web", "assets", "anpm-icon.ico"),
    path.join(__dirname, "..", "web", "assets", "anpm-icon-256.png"),
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) return p;
  }
  return undefined;
}

function checkHealth() {
  return new Promise((resolve) => {
    const req = http.get(`${BASE_URL}/api/health`, { timeout: 900 }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function ensureBackend() {
  if (await checkHealth()) {
    return true;
  }
  ownsBackend = true;
  if (process.platform === "win32") {
    backendProc = spawn(
      "wsl.exe",
      ["-e", "bash", "-lc", `cd '${WSL_REPO}' && bash scripts/dev.sh run python scripts/anpm_web_desktop.py --port ${PORT}`],
      { stdio: "ignore", windowsHide: true },
    );
  } else {
    backendProc = spawn(
      "bash",
      ["-lc", `cd '${WSL_REPO}' && bash scripts/dev.sh run python scripts/anpm_web_desktop.py --port ${PORT}`],
      { stdio: "ignore" },
    );
  }
  backendProc.on("exit", () => {
    backendProc = null;
  });

  for (let i = 0; i < 60; i++) {
    if (await checkHealth()) return true;
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

function makeWindowOptions({ width, height, minWidth, minHeight, title }) {
  return {
    width,
    height,
    minWidth,
    minHeight,
    title,
    icon: ICON_PATH,
    backgroundColor: "#090e10",
    show: false,
    autoHideMenuBar: true,
    titleBarStyle: process.platform === "win32" ? "hidden" : "default",
    ...(process.platform === "win32"
      ? {
          titleBarOverlay: {
            color: "#10181b",
            symbolColor: "#e8f1ee",
            height: 46,
          },
        }
      : {}),
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  };
}

function createMainWindow() {
  mainWindow = new BrowserWindow(
    makeWindowOptions({
      width: 1440,
      height: 920,
      minWidth: 960,
      minHeight: 680,
      title: "ANPM · Research Console",
    }),
  );

  mainWindow.once("ready-to-show", () => {
    mainWindow.show();
    mainWindow.focus();
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith(`${BASE_URL}/?view=cortex`)) {
      openCortexWindow();
      return { action: "deny" };
    }
    if (url.startsWith("http://") || url.startsWith("https://")) {
      shell.openExternal(url);
    }
    return { action: "deny" };
  });

  mainWindow.on("closed", () => {
    mainWindow = null;
  });

  mainWindow.loadURL(BASE_URL);
}

function openCortexWindow() {
  if (cortexWindow && !cortexWindow.isDestroyed()) {
    if (cortexWindow.isMinimized()) cortexWindow.restore();
    cortexWindow.focus();
    return;
  }
  cortexWindow = new BrowserWindow(
    makeWindowOptions({
      width: 1260,
      height: 840,
      minWidth: 760,
      minHeight: 540,
      title: "ANPM · 3D Neural Pathway Cortex",
    }),
  );

  cortexWindow.once("ready-to-show", () => {
    cortexWindow.show();
    cortexWindow.focus();
  });

  cortexWindow.on("closed", () => {
    cortexWindow = null;
  });

  cortexWindow.loadURL(`${BASE_URL}/?view=cortex`);
}

ipcMain.handle("anpm:open-cortex-window", () => {
  openCortexWindow();
  return true;
});

ipcMain.handle("anpm:set-always-on-top", (event, flag) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  if (win && !win.isDestroyed()) {
    win.setAlwaysOnTop(Boolean(flag));
    return win.isAlwaysOnTop();
  }
  return false;
});

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on("second-instance", () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.focus();
    }
  });

  app.whenReady().then(async () => {
    Menu.setApplicationMenu(null);
    const ok = await ensureBackend();
    if (!ok) {
      console.error(`ANPM backend did not become ready at ${BASE_URL}`);
    }
    createMainWindow();
  });
}

app.on("window-all-closed", () => {
  if (ownsBackend && backendProc && !backendProc.killed) {
    try {
      backendProc.kill();
    } catch {}
  }
  if (process.platform !== "darwin") {
    app.quit();
  }
});
