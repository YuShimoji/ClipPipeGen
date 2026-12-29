const { app, BrowserWindow, ipcMain } = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { spawn } = require("node:child_process");
const argsBuilders = require("./args.cjs");
const stageActions = require("./stage_actions.cjs");
const { createPreviewReader } = require("./preview_reader.cjs");

const repoRoot = path.resolve(__dirname, "..");
// Workspace root = where episodes/ and local config live. Defaults to the repo
// checkout; CLIPPIPEGEN_WORKSPACE lets a worktree build operate on the main
// checkout's episodes without copying them. Ledger paths are relative to it.
const workspaceRoot = path.resolve(process.env.CLIPPIPEGEN_WORKSPACE || repoRoot);
const smokeMode = process.argv.includes("--smoke");
// 担当（AI）の検査では、窓を出さず音も鳴らさない（本人 2026-12-23）。かんばんの担当と、
// 外から操作する起動（--remote-debugging-port）は、指定を忘れても必ずこの形になる。
const quietMode = process.argv.includes("--quiet") || process.env.CLIPPIPEGEN_QUIET === "1" ||
  Boolean(process.env.RECORDINATOR_WORKER_EXPECT) || app.commandLine.hasSwitch("remote-debugging-port");
if (quietMode) app.commandLine.appendSwitch("mute-audio");
const previewReader = createPreviewReader(workspaceRoot);

function createWindow() {
  const win = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 980,
    minHeight: 680,
    title: "ClipPipeGen",
    show: !quietMode,
    skipTaskbar: quietMode,
    backgroundColor: "#f6f4ef",
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      backgroundThrottling: !quietMode,
      offscreen: quietMode,
    },
  });
  if (quietMode) win.webContents.setAudioMuted(true);

  win.loadFile(path.join(__dirname, "renderer.html"));
}

ipcMain.handle("episode:status", async (_event, episodeDir) => {
  return runStatusEpisode(episodeDir || "samples/episode_example");
});

ipcMain.handle("workspace:info", async () => ({
  repoRoot: toSlash(repoRoot),
  workspaceRoot: toSlash(workspaceRoot),
  source: process.env.CLIPPIPEGEN_WORKSPACE ? "CLIPPIPEGEN_WORKSPACE" : "repo checkout (default)",
  python: pythonExecutable(),
}));

ipcMain.handle("episodes:list", async () => listEpisodes());

ipcMain.handle("episode:outputUrl", (_event, relativePath) => {
  // Resolve symlinks before checking containment. Never pass a ledger URL through.
  const root = fs.realpathSync(workspaceRoot);
  const file = fs.realpathSync(path.resolve(root, relativePath));
  const relative = path.relative(root, file);
  if (path.isAbsolute(relative) || relative.startsWith(".." + path.sep) ||
      path.extname(file).toLowerCase() !== ".mp4" || !fs.statSync(file).isFile()) {
    throw new Error("Expected a workspace MP4");
  }
  return pathToFileURL(file).href;
});

// The viewing page an entry already writes, in its own window. Its notes download is
// saved beside the page, and the main window is told where, so nobody copies a path.
ipcMain.handle("entry:open", async (event, relativePath) => {
  const root = fs.realpathSync(workspaceRoot);
  const file = fs.realpathSync(path.resolve(root, relativePath));
  const relative = toSlash(path.relative(root, file));
  if (path.isAbsolute(relative) || relative.startsWith("../") || !/\/review\/entries\/[^/]+\/index\.html$/.test(relative)) {
    throw new Error("Expected a workspace viewing page");
  }
  const win = new BrowserWindow({
    width: 900,
    height: 760,
    show: !quietMode,
    skipTaskbar: quietMode,
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, offscreen: quietMode },
  });
  if (quietMode) win.webContents.setAudioMuted(true);
  win.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  win.webContents.on("will-navigate", (navigation) => navigation.preventDefault());
  const { session } = win.webContents;
  const saveNotes = (_event, item, source) => {
    if (source !== win.webContents) return;
    const name = `notes_${new Date().toISOString().replace(/\D/g, "").slice(0, 14)}.json`;
    item.setSavePath(path.join(path.dirname(file), name));
    item.once("done", (_done, result) => {
      if (result === "completed" && !event.sender.isDestroyed()) {
        event.sender.send("entry:notes", `${path.posix.dirname(relative)}/${name}`);
      }
    });
  };
  session.on("will-download", saveNotes);
  win.once("closed", () => session.removeListener("will-download", saveNotes));
  await win.loadFile(file);
  return true;
});

// ---------- SH-03d stage actions / SH-11 decision form ----------

const runningChildren = new Map();

ipcMain.handle("actions:specs", async () => stageActions.STAGE_ACTIONS);

ipcMain.handle("decision:kinds", async () => {
  const result = await spawnPython(["-m", "src.cli.main", "record-decision", "--list-kinds"]);
  if (!result.ok) return { ok: false, error: result.error || result.stderr || "record-decision --list-kinds failed" };
  try {
    return { ok: true, kinds: JSON.parse(result.stdout) };
  } catch (error) {
    return { ok: false, error: `invalid kind list: ${error.message}` };
  }
});

ipcMain.handle("action:runStage", async (event, request) => {
  const { runId, actionId, values, fixedValues, preview } = request || {};
  return safeRunStreaming(event.sender, runId, () =>
    stageActions.buildStageActionArgs(actionId, values || {}, fixedValues || {}, { preview: preview === true }),
  );
});

ipcMain.handle("action:recordDecision", async (event, request) => {
  const { runId, payload } = request || {};
  return safeRunStreaming(event.sender, runId, () => stageActions.buildRecordDecisionArgs(payload || {}));
});

ipcMain.handle("action:cancel", async (_event, runId) => {
  const child = runningChildren.get(runId);
  if (!child) return { ok: false, error: "no running action with this id" };
  if (process.platform === "win32" && child.pid) {
    // child.kill() stops only python; FFmpeg started by the CLI would keep
    // writing into the output folder. Stop the whole process tree.
    spawn("taskkill", ["/pid", String(child.pid), "/T", "/F"], { windowsHide: true });
  } else {
    child.kill();
  }
  return { ok: true };
});

ipcMain.handle("preview:read", async (_event, episodeDir) => {
  return previewReader.readPreviewPack(episodeDir || "samples/episode_example");
});

ipcMain.handle("action:setCompliance", async (_event, payload) =>
  safeRunCli(() => argsBuilders.buildSetComplianceArgs(payload || {}))
);

ipcMain.handle("action:registerMaterial", async (_event, payload) =>
  safeRunCli(() => argsBuilders.buildRegisterMaterialArgs(payload || {}))
);

ipcMain.handle("action:patchThumbnail", async (_event, payload) =>
  safeRunCli(() => argsBuilders.buildPatchThumbnailArgs(payload || {}))
);

ipcMain.handle("action:initEditPack", async (_event, payload) =>
  safeRunCli(() => argsBuilders.buildInitEditPackArgs(payload || {}))
);

ipcMain.handle("action:validateEditPack", async (_event, payload) =>
  safeRunCli(() => argsBuilders.buildValidateEditPackArgs(payload || {}))
);

ipcMain.handle("action:addCutCandidate", async (_event, payload) =>
  safeRunCli(() => argsBuilders.buildAddCutCandidateArgs(payload || {}))
);

function pythonExecutable() {
  return process.env.CLIPPIPEGEN_PYTHON || "python";
}

function toSlash(value) {
  return String(value).replace(/\\/g, "/");
}

function listEpisodes() {
  const out = [];
  const episodesDir = path.join(workspaceRoot, "episodes");
  try {
    for (const entry of fs.readdirSync(episodesDir, { withFileTypes: true })) {
      if (!entry.isDirectory() || entry.name.startsWith(".") || entry.name.startsWith("_")) continue;
      const full = path.join(episodesDir, entry.name);
      out.push({ id: entry.name, dir: `episodes/${entry.name}`, mtimeMs: fs.statSync(full).mtimeMs });
    }
  } catch (_error) {
    // no episodes/ yet: the list stays empty and the sample row below remains.
  }
  out.sort((a, b) => b.mtimeMs - a.mtimeMs);
  const sample = path.join(workspaceRoot, "samples", "episode_example");
  if (fs.existsSync(sample)) {
    out.push({ id: "episode_example (sample)", dir: "samples/episode_example", mtimeMs: fs.statSync(sample).mtimeMs });
  }
  return { workspaceRoot: toSlash(workspaceRoot), episodes: out };
}

// `python -m` puts the cwd first on sys.path, so with cwd = workspace it would
// import the workspace checkout's src/ instead of this repo's. The bootstrap
// pins this repo first and then runs the same CLI entry point.
const CLI_BOOTSTRAP =
  "import sys; sys.path.insert(0, sys.argv.pop(1)); " +
  "from src.cli.main import main; raise SystemExit(main())";

function cliProcessArgs(args) {
  if (args[0] === "-m" && args[1] === "src.cli.main") {
    return ["-c", CLI_BOOTSTRAP, repoRoot, ...args.slice(2)];
  }
  return args;
}

function spawnPython(args, hooks = {}) {
  return new Promise((resolve) => {
    // cwd = workspace so episode-relative paths resolve the same way the CLI
    // records them in ledgers and manifests.
    const child = spawn(pythonExecutable(), cliProcessArgs(args), {
      cwd: workspaceRoot,
      windowsHide: true,
      // PYTHONUTF8: CLI modules that read ffmpeg/yt-dlp output with text=True
      // would otherwise decode with cp932 on Japanese Windows and drop stderr.
      env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
    });
    if (hooks.onSpawn) hooks.onSpawn(child);
    let stdout = "";
    let stderr = "";
    child.stdout.on("data", (chunk) => {
      stdout += chunk.toString();
      if (hooks.onChunk) hooks.onChunk("stdout", chunk.toString());
    });
    child.stderr.on("data", (chunk) => {
      stderr += chunk.toString();
      if (hooks.onChunk) hooks.onChunk("stderr", chunk.toString());
    });
    child.on("error", (error) => {
      resolve({
        ok: false,
        code: null,
        stdout,
        stderr,
        error: String(error.message || error),
        argv: args,
      });
    });
    child.on("close", (code) => {
      resolve({ ok: code === 0, code, stdout, stderr, argv: args });
    });
  });
}

function runStatusEpisode(episodeDir) {
  const args = [
    "-m",
    "src.cli.main",
    "status-episode",
    "--episode-dir",
    episodeDir,
    "--format",
    "json",
  ];
  return spawnPython(args).then((result) => {
    if (!result.ok) {
      return {
        ok: false,
        code: result.code,
        error: result.error || result.stderr || "status-episode failed",
        stdout: result.stdout,
        stderr: result.stderr,
      };
    }
    try {
      return { ok: true, status: JSON.parse(result.stdout) };
    } catch (error) {
      return {
        ok: false,
        error: `status-episode returned invalid JSON: ${error.message}`,
        stdout: result.stdout,
        stderr: result.stderr,
      };
    }
  });
}

async function runCli(args) {
  const fullArgs = ["-m", "src.cli.main", ...args];
  const result = await spawnPython(fullArgs);
  return {
    ok: result.ok,
    code: result.code,
    stdout: result.stdout,
    stderr: result.stderr,
    error: result.error,
    argv: result.argv,
    command: ["python", ...fullArgs],
  };
}

async function safeRunStreaming(sender, runId, buildArgs) {
  let args;
  try {
    args = buildArgs();
  } catch (error) {
    return {
      ok: false,
      code: null,
      stdout: "",
      stderr: "",
      error: String((error && error.message) || error),
      command: ["python", "-m", "src.cli.main"],
    };
  }
  const fullArgs = ["-m", "src.cli.main", ...args];
  const result = await spawnPython(fullArgs, {
    onSpawn: (child) => runningChildren.set(runId, child),
    onChunk: (stream, chunk) => {
      if (!sender.isDestroyed()) sender.send("action:output", { runId, stream, chunk });
    },
  });
  runningChildren.delete(runId);
  return { ...result, command: ["python", ...fullArgs] };
}

async function safeRunCli(buildArgs) {
  try {
    const args = buildArgs();
    return await runCli(args);
  } catch (error) {
    return {
      ok: false,
      code: null,
      stdout: "",
      stderr: "",
      error: String((error && error.message) || error),
      argv: [],
      command: ["python", "-m", "src.cli.main"],
    };
  }
}

app.whenReady().then(() => {
  if (smokeMode) {
    console.log("electron smoke: OK");
    app.quit();
    return;
  }
  createWindow();
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on("window-all-closed", () => {
  if (process.platform !== "darwin") app.quit();
});
