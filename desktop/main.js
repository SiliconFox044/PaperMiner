const { app, BrowserWindow, dialog } = require("electron");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");

let backendProcess = null;
let mainWindow = null;
let splashWindow = null;
let logPaths = null;

function getWindowIconPath() {
  if (process.platform === "win32") {
    return path.join(__dirname, "assets", "paperminer-icon.ico");
  }
  return path.join(__dirname, "assets", "paperminer-icon.png");
}

function getLogPaths() {
  if (logPaths) {
    return logPaths;
  }

  const root = process.env.LOCALAPPDATA
    ? path.join(process.env.LOCALAPPDATA, "PaperMiner")
    : path.join(app.getPath("userData"), "PaperMiner");
  const logDir = path.join(root, "logs");
  fs.mkdirSync(logDir, { recursive: true });
  logPaths = {
    logDir,
    desktop: path.join(logDir, "desktop.log"),
    backend: path.join(logDir, "backend.log"),
  };
  ensureUtf8BomLog(logPaths.desktop);
  ensureUtf8BomLog(logPaths.backend);
  return logPaths;
}

function ensureUtf8BomLog(filePath) {
  const bom = Buffer.from([0xef, 0xbb, 0xbf]);
  try {
    if (!fs.existsSync(filePath)) {
      fs.writeFileSync(filePath, bom);
      return;
    }
    const existing = fs.readFileSync(filePath);
    if (existing.length === 0) {
      fs.writeFileSync(filePath, bom);
      return;
    }
    if (!existing.subarray(0, 3).equals(bom)) {
      fs.writeFileSync(filePath, Buffer.concat([bom, existing]));
    }
  } catch (error) {
    // Logging should never prevent the app from starting.
  }
}

function appendLog(filePath, message) {
  const line = `[${new Date().toISOString()}] ${message}\n`;
  fs.appendFile(filePath, line, { encoding: "utf8" }, () => {});
}

function appendRawLog(filePath, chunk) {
  fs.appendFile(filePath, chunk, { encoding: "utf8" }, () => {});
}

function attachBackendLogging(childProcess) {
  const logs = getLogPaths();
  childProcess.stdout?.on("data", (chunk) => {
    appendRawLog(logs.backend, chunk.toString("utf8"));
  });
  childProcess.stderr?.on("data", (chunk) => {
    appendRawLog(logs.backend, chunk.toString("utf8"));
  });
}

function showSplash() {
  splashWindow = new BrowserWindow({
    width: 420,
    height: 260,
    frame: false,
    icon: getWindowIconPath(),
    resizable: false,
    movable: false,
    show: true,
    backgroundColor: "#fefdf6",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
    },
  });

  const html = `
    <html>
      <body style="margin:0;font-family:Segoe UI, sans-serif;background:#fefdf6;color:#334155;display:flex;align-items:center;justify-content:center;">
        <div style="text-align:center;padding:24px;">
          <div style="letter-spacing:0.3em;font-size:12px;color:#94a3b8;">PAPERMINER DESKTOP</div>
          <h2 style="margin:16px 0 8px;">正在启动服务...</h2>
          <p style="margin:0;color:#64748b;">首次启动可能需要几秒钟，请稍候。</p>
        </div>
      </body>
    </html>
  `;
  splashWindow.loadURL(`data:text/html;charset=utf-8,${encodeURIComponent(html)}`);
}

function findAvailablePort(startPort = 47821) {
  return new Promise((resolve, reject) => {
    const tryPort = (port) => {
      const server = net.createServer();
      server.unref();
      server.on("error", () => tryPort(port + 1));
      server.listen({ port, host: "127.0.0.1" }, () => {
        const { port: resolvedPort } = server.address();
        server.close(() => resolve(resolvedPort));
      });
    };
    tryPort(startPort);
  });
}

function getBackendCommand(port) {
  const logs = getLogPaths();
  const env = {
    ...process.env,
    APP_MODE: "desktop",
    APP_PORT: String(port),
    APP_HOST: "127.0.0.1",
    APP_LOG_DIR: logs.logDir,
    PAPERMINER_LOG_DIR: logs.logDir,
    PYTHONUTF8: "1",
    PYTHONIOENCODING: "utf-8",
    SERVE_FRONTEND_STATIC: "1",
    APP_FRONTEND_DIST_DIR: app.isPackaged
      ? path.join(process.resourcesPath, "frontend-dist")
      : path.resolve(__dirname, "..", "frontend", "dist"),
  };

  if (app.isPackaged) {
    return {
      command: path.join(process.resourcesPath, "backend", "paperminer-backend", "paperminer-backend.exe"),
      args: [],
      env,
    };
  }

  return {
    command: process.env.PAPERMINER_PYTHON_PATH || "python",
    args: [path.resolve(__dirname, "..", "desktop_runner.py")],
    env,
  };
}

async function waitForBackend(port, retries = 60) {
  for (let attempt = 0; attempt < retries; attempt += 1) {
    try {
      const response = await fetch(`http://127.0.0.1:${port}/api/health`);
      if (response.ok) {
        return true;
      }
    } catch (error) {
      // backend still booting
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  return false;
}

function launchMainWindow(port) {
  mainWindow = new BrowserWindow({
    width: 1440,
    height: 960,
    minWidth: 1120,
    minHeight: 760,
    icon: getWindowIconPath(),
    backgroundColor: "#fefdf6",
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
    },
  });

  mainWindow.once("ready-to-show", () => {
    if (splashWindow && !splashWindow.isDestroyed()) {
      splashWindow.close();
    }
    mainWindow.show();
  });

  mainWindow.loadURL(`http://127.0.0.1:${port}`);
}

function shutdownBackend() {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill();
  }
  backendProcess = null;
}

async function bootDesktopApp() {
  showSplash();

  const logs = getLogPaths();
  appendLog(logs.desktop, `PaperMiner desktop booting, packaged=${app.isPackaged}`);

  const port = await findAvailablePort();
  const backend = getBackendCommand(port);
  appendLog(logs.desktop, `Starting backend on 127.0.0.1:${port}: ${backend.command}`);
  backendProcess = spawn(backend.command, backend.args, {
    env: backend.env,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });
  attachBackendLogging(backendProcess);

  backendProcess.on("exit", (code) => {
    appendLog(logs.desktop, `Backend exited with code=${code ?? "unknown"}`);
    if (!app.isQuiting) {
      dialog.showErrorBox("PaperMiner 后端已退出", `后台服务异常退出，退出码：${code ?? "unknown"}`);
      app.quit();
    }
  });

  const ready = await waitForBackend(port);
  if (!ready) {
    shutdownBackend();
    appendLog(logs.desktop, "Backend health check timed out");
    dialog.showErrorBox("PaperMiner 启动失败", "后端服务未能在预期时间内完成启动。");
    app.quit();
    return;
  }

  appendLog(logs.desktop, `Backend healthy on 127.0.0.1:${port}`);
  launchMainWindow(port);
}

app.on("before-quit", () => {
  app.isQuiting = true;
  shutdownBackend();
});

app.whenReady().then(bootDesktopApp);

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") {
    app.quit();
  }
});
