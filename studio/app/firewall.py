from __future__ import annotations
"""Windows Firewall and the tablet review (phase 7).

The first time the tablet server listens on the Wi-Fi, Windows asks whether the program may accept
connections. "Cancel" there makes a Block rule for the program, and on a network Windows calls
"Public" incoming connections are blocked anyway; in both cases the tablet just cannot open the page,
with no message. Studio looks at the rules once when the tablet is turned on and says what is wrong.

check(): {"state": "ok" | "blocked" | "public" | "unknown", ...}, only on Windows ({} elsewhere).
    Read with PowerShell (Get-NetFirewallRule, Get-NetConnectionProfile); values are read as the
    English enum names, so a Windows in Portuguese reads the same.
allow(ports): asks Windows (its own "Do you want to allow…" prompt, as administrator) to remove the
    program's Block rules and allow it on Private networks, for the tablet ports only. Nothing is
    changed unless the user says Yes there.

STUDIO_FAKE_FIREWALL=blocked|public shows the message on any computer (to check the interface).
"""
import base64
import json
import os
import subprocess
import sys

NO_WINDOW = 0x08000000                      # CREATE_NO_WINDOW: no black console window
RULE_NAME = "Natviu Studio (tablet review)"


def _ps(script: str, timeout: int = 40) -> str:
    code = base64.b64encode(script.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", code],
                       capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[-300:])
    return r.stdout


def _quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


CHECK = """
$p = {program}
$r = @(Get-NetFirewallApplicationFilter -Program $p -ErrorAction SilentlyContinue |
       Get-NetFirewallRule -ErrorAction SilentlyContinue |
       Where-Object {{ $_.Enabled.ToString() -eq 'True' -and $_.Direction.ToString() -eq 'Inbound' }} |
       ForEach-Object {{ [pscustomobject]@{{ action = $_.Action.ToString(); profile = $_.Profile.ToString() }} }})
$n = @(Get-NetConnectionProfile -ErrorAction SilentlyContinue | ForEach-Object {{ $_.NetworkCategory.ToString() }})
@{{ rules = $r; networks = $n }} | ConvertTo-Json -Compress -Depth 3
"""

ALLOW = """
$p = {program}
Get-NetFirewallApplicationFilter -Program $p -ErrorAction SilentlyContinue | Get-NetFirewallRule -ErrorAction SilentlyContinue |
  Where-Object {{ $_.Action.ToString() -eq 'Block' -and $_.Direction.ToString() -eq 'Inbound' }} | Remove-NetFirewallRule
Get-NetFirewallRule -DisplayName {name} -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName {name} -Direction Inbound -Program $p -Action Allow -Profile Private -Protocol TCP -LocalPort {ports} | Out-Null
"""


def program() -> str:
    return sys.executable


def _covers(profile: str, network: str) -> bool:
    """Does a rule's profile ("Any", "Private", "Domain, Private"…) apply to this network category?"""
    names = {p.strip().lower() for p in profile.split(",")}
    net = "domain" if network.lower().startswith("domain") else network.lower()
    return "any" in names or net in names


def judge(rules: list, networks: list) -> dict:
    """From the program's inbound rules and the active networks: what the user must know."""
    nets = [n for n in networks if n] or ["Private"]
    blocked = [n for n in nets if any(r["action"] == "Block" and _covers(r["profile"], n) for r in rules)]
    allowed = [n for n in nets if any(r["action"] == "Allow" and _covers(r["profile"], n) for r in rules)]
    if blocked:
        return dict(state="blocked", networks=nets)
    if "Public" in nets and "Public" not in allowed:
        return dict(state="public", networks=nets)
    return dict(state="ok", networks=nets)


def check() -> dict:
    fake = os.environ.get("STUDIO_FAKE_FIREWALL")
    if fake in ("blocked", "public"):
        return dict(state=fake, networks=["Public" if fake == "public" else "Private"], fake=True)
    if os.name != "nt":
        return {}
    try:
        data = json.loads(_ps(CHECK.format(program=_quote(program()))) or "{}")
    except (RuntimeError, ValueError, OSError, subprocess.TimeoutExpired):
        return dict(state="unknown")
    rules = data.get("rules") or []
    rules = [rules] if isinstance(rules, dict) else rules       # one item comes as an object
    nets = data.get("networks") or []
    nets = [nets] if isinstance(nets, str) else nets
    return judge(rules, nets)


def allow(first_port: int, last_port: int) -> bool:
    """Asks Windows, as administrator, to let the tablet in on Private networks. True when it was done."""
    if os.name != "nt":
        return False
    script = ALLOW.format(program=_quote(program()), name=_quote(RULE_NAME), ports=f"{first_port}-{last_port}")
    code = base64.b64encode(script.encode("utf-16-le")).decode()
    outer = ("Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
             f"-ArgumentList '-NoProfile','-NonInteractive','-EncodedCommand','{code}'")
    try:
        _ps(outer, timeout=300)
    except (RuntimeError, OSError, subprocess.TimeoutExpired):
        return False                          # the user said No, or Windows refused
    return True
