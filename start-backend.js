const fs = require("node:fs");
const path = require("node:path");
const { spawn, spawnSync } = require("node:child_process");

const root = __dirname;

function configuredPython() {
  if (process.env.SAJAG_PYTHON) {
    return { command: process.env.SAJAG_PYTHON, args: [] };
  }

  const virtualEnvironments =
    process.platform === "win32"
      ? [
          path.join(root, ".venv", "Scripts", "python.exe"),
          path.join(root, "venv", "Scripts", "python.exe"),
          path.join(root, "env", "Scripts", "python.exe"),
        ]
      : [
          path.join(root, ".venv", "bin", "python"),
          path.join(root, "venv", "bin", "python"),
          path.join(root, "env", "bin", "python"),
        ];
  const environmentPython = virtualEnvironments.find((candidate) =>
    fs.existsSync(candidate),
  );
  if (environmentPython) {
    return { command: environmentPython, args: [] };
  }

  const candidates =
    process.platform === "win32"
      ? [
          { command: "python", args: [] },
          { command: "py", args: ["-3"] },
        ]
      : [{ command: "python3", args: [] }, { command: "python", args: [] }];

  for (const candidate of candidates) {
    const check = spawnSync(
      candidate.command,
      [...candidate.args, "-c", "import fastapi, pydantic, dotenv, multipart"],
      { cwd: root, stdio: "ignore", windowsHide: true },
    );
    if (!check.error && check.status === 0) {
      return candidate;
    }
  }

  throw new Error(
    "No Python environment with the Sajag backend dependencies was found. Install backend\\requirements.txt or set SAJAG_PYTHON.",
  );
}

let python;
try {
  python = configuredPython();
} catch (error) {
  console.error(error.message);
  process.exit(1);
}

const executable = process.platform === "win32" ? "uvicorn" : "uvicorn";
const executableArgs = [
  "backend.main:app",
  "--host",
  "0.0.0.0",
  "--port",
  "8000",
];
const pythonArgs = [...python.args, "-m", executable, ...executableArgs];
console.log(`Starting Sajag backend with ${python.command} on port 8000...`);

const server = spawn(python.command, pythonArgs, {
  cwd: root,
  stdio: "inherit",
  windowsHide: false,
  env: {
    ...process.env,
    PYTHONPATH: [root, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter),
  },
});

server.on("error", (error) => {
  console.error(`Could not start the Sajag backend: ${error.message}`);
  process.exitCode = 1;
});

server.on("exit", (code, signal) => {
  if (signal) {
    console.log(`Backend stopped (${signal}).`);
    return;
  }
  process.exitCode = code ?? 1;
});
