#!/usr/bin/env node
// Starts Natviu Studio's MCP server for Claude (Desktop extension and Claude Code plugin).
//
// Which Studio, first match wins:
//   1. NATVIU_STUDIO_PROGRAM: the program file, run with --mcp;
//   2. NATVIU_STUDIO_SOURCE: a folder with Studio's source code, run as `python -m studio mcp`
//      (NATVIU_STUDIO_PYTHON, else <folder>/.venv's Python, else python3 / python);
//   3. the installed program in its usual place (Mac: Applications; Windows: the user's Programs).
// When none is found, a tiny stand-in server answers with one tool that says how to install Studio,
// so the user sees a clear message in Claude instead of a broken extension.
// No dependencies: Claude Desktop runs this with its own Node.
"use strict";
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const env = (k) => {
  const v = (process.env[k] || "").trim();
  return v.startsWith("${") ? "" : v;      // a setting left empty may arrive unfilled
};
const exists = (p) => { try { return !!p && fs.statSync(p).isFile(); } catch { return false; } };
const isDir = (p) => { try { return !!p && fs.statSync(p).isDirectory(); } catch { return false; } };

function installed() {
  const home = os.homedir();
  const places = process.platform === "darwin"
    ? ["/Applications", path.join(home, "Applications")].map((d) => path.join(d, "Natviu Studio.app", "Contents", "MacOS", "Natviu Studio"))
    : process.platform === "win32"
      ? [process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, "Programs", "Natviu Studio", "Natviu Studio.exe"),
         process.env.ProgramFiles && path.join(process.env.ProgramFiles, "Natviu Studio", "Natviu Studio.exe")]
      : [];
  return places.find(exists);
}

// Programs from before the Claude support would open their window on --mcp: they lack this file.
function mcpReady(program) {
  const d = path.dirname(program);
  return [path.join(d, "_internal"), path.join(d, "..", "Resources"), path.join(d, "..", "Frameworks"), d]
    .some((dir) => exists(path.join(dir, "mcp-ready.txt")));
}

function sourcePython(src) {
  const own = process.platform === "win32" ? path.join(src, ".venv", "Scripts", "python.exe") : path.join(src, ".venv", "bin", "python");
  return env("NATVIU_STUDIO_PYTHON") || (exists(own) ? own : process.platform === "win32" ? "python" : "python3");
}

function pick() {
  const program = env("NATVIU_STUDIO_PROGRAM");
  if (exists(program)) return { cmd: program, args: ["--mcp"] };
  const src = env("NATVIU_STUDIO_SOURCE");
  if (src && isDir(path.join(src, "studio"))) return { cmd: sourcePython(src), args: ["-m", "studio", "mcp"], cwd: src };
  const app = installed();
  if (app && mcpReady(app)) return { cmd: app, args: ["--mcp"] };
  if (app) return { old: true };
  return null;
}

const HELP = "Natviu Studio was not found on this computer. Install it (free) from https://natviu.org/studio/ " +
  "and restart Claude. If you run Studio from its source code, give that folder in the extension's settings.";

function standIn() {
  // Just enough MCP (JSON-RPC over stdin/stdout, one message per line) to explain what is missing.
  let buf = "";
  const send = (msg) => process.stdout.write(JSON.stringify(msg) + "\n");
  process.stdin.setEncoding("utf8");
  process.stdin.on("data", (chunk) => {
    buf += chunk;
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 1);
      if (!line) continue;
      let m;
      try { m = JSON.parse(line); } catch { continue; }
      if (m.id === undefined) continue;                 // notifications need no answer
      if (m.method === "initialize") {
        send({ jsonrpc: "2.0", id: m.id, result: {
          protocolVersion: (m.params && m.params.protocolVersion) || "2025-06-18",
          capabilities: { tools: {} }, serverInfo: { name: "Natviu Studio (not installed)", version: "0" },
          instructions: HELP_NOW } });
      } else if (m.method === "tools/list") {
        send({ jsonrpc: "2.0", id: m.id, result: { tools: [{
          name: "how_to_install_natviu_studio", description: HELP_NOW,
          inputSchema: { type: "object", properties: {} } }] } });
      } else if (m.method === "tools/call") {
        send({ jsonrpc: "2.0", id: m.id, result: { content: [{ type: "text", text: HELP_NOW }], isError: true } });
      } else if (m.method === "ping") {
        send({ jsonrpc: "2.0", id: m.id, result: {} });
      } else {
        send({ jsonrpc: "2.0", id: m.id, error: { code: -32601, message: "Method not found" } });
      }
    }
  });
}

const OLD = "The Natviu Studio installed on this computer is older than the version that works with Claude. " +
  "Install the latest one (free) from https://natviu.org/studio/ and restart Claude.";

let HELP_NOW = HELP;
const how = pick();
if (!how || how.old) {
  if (how) HELP_NOW = OLD;
  process.stderr.write(HELP_NOW + "\n");
  standIn();
} else {
  const child = spawn(how.cmd, how.args, { cwd: how.cwd, stdio: "inherit", env: process.env, windowsHide: true });
  child.on("error", (e) => { process.stderr.write(`Natviu Studio could not start (${how.cmd}): ${e.message}\n`); standIn(); });
  child.on("exit", (code, signal) => process.exit(signal ? 1 : code || 0));
  for (const s of ["SIGINT", "SIGTERM"]) process.on(s, () => child.kill(s));
}
