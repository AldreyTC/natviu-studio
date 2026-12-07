"""Checks that a built Natviu Studio answers Claude: runs `<program> --mcp` (or any command given),
sends the MCP handshake and asks for the tools. Used by .github/workflows/installers.yml.

    python packaging/claude/check_mcp.py "dist/Natviu Studio/Natviu Studio.exe" --mcp
"""
import json
import subprocess
import sys
import threading

EXPECTED = {"list_expeditions", "day_summary", "set_rating", "set_species", "photo_preview"}


def main(cmd: list[str]) -> int:
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    send = lambda m: (p.stdin.write(json.dumps(m) + "\n"), p.stdin.flush())
    answers: dict = {}
    stray: list = []

    def read():
        for line in p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                print("not JSON on stdout:", line.rstrip()[:200])
                stray.append(line)
                continue
            if "id" in m:
                answers[m["id"]] = m
            if 2 in answers:
                return

    t = threading.Thread(target=read, daemon=True)
    t.start()
    send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
          "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "check", "version": "1"}}})
    send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    t.join(timeout=180)
    p.kill()
    info = answers.get(1, {}).get("result", {}).get("serverInfo", {})
    tools = {x["name"] for x in answers.get(2, {}).get("result", {}).get("tools", [])}
    print("server:", info.get("name"), "| tools:", len(tools))
    if stray:
        print("other text on stdout would break Claude's connection")
        return 1
    if EXPECTED <= tools:
        return 0
    print("missing tools:", sorted(EXPECTED - tools))
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
