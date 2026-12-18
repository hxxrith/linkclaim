#!/usr/bin/env python3
"""linkclaim - claim a shared physical link by route metric, not by disconnecting.

Two NICs, one cable/line. The primary owns the link (low metric); the
secondary stays standby (high metric). On primary-down the secondary is
promoted; on primary-up ownership is reclaimed.

Windows only - uses PowerShell for NetConnectionStatus and route metrics.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

STATE = Path.home() / ".linkclaim.json"
POLL = 2.0
OWNER_METRIC = 10
STANDBY_METRIC = 254


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(data, action, detail):
    data.setdefault("events", []).append({"time": now(), "action": action, "detail": detail})
    data["events"] = data["events"][-200:]
    print(f"{data['events'][-1]['time'][11:19]}  {action:<9} {detail}")


def load():
    if not STATE.exists():
        return {"primary": None, "secondary": None, "owner": None, "events": []}
    with STATE.open(encoding="utf-8") as f:
        return json.load(f)


def save(data):
    with STATE.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def ps(script, *, parameters=None):
    """Run a fixed PowerShell script; pass selected values as process data."""
    env = None if parameters is None else {**os.environ, **parameters}
    script = "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false); " + script
    r = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
    )
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or r.stdout.strip())
    return r.stdout.strip()


def adapters():
    """Return connected/disconnected NIC aliases and system-assigned indexes."""
    script = """
    $adapters = @(Get-CimInstance Win32_NetworkAdapter -ErrorAction Stop |
      Where-Object { $_.NetConnectionStatus -in 2,7 -and $_.MACAddress -and $_.NetConnectionID } |
      ForEach-Object {
        [pscustomobject]@{
          name = $_.NetConnectionID
          mac = $_.MACAddress
          status = if ($_.NetConnectionStatus -eq 2) {'up'} else {'down'}
          index = $_.InterfaceIndex
        }
      })
    ConvertTo-Json -InputObject $adapters -Compress
    """
    return json.loads(ps(script))


def set_metric(name, metric):
    """Resolve the alias, then use a validated numeric IPv4 interface index."""
    adapter = find(None, name)
    if adapter is None:
        return "missing"
    index = adapter["index"]
    if type(index) is not int or not 1 <= index <= 0xffffffff:
        raise ValueError("invalid interface index")
    if type(metric) is not int or not 1 <= metric <= 9999:
        raise ValueError("invalid interface metric")
    script = """
    $i = Get-NetIPInterface -InterfaceIndex ([uint32]$env:LINKCLAIM_INTERFACE_INDEX) -AddressFamily IPv4 -ErrorAction SilentlyContinue
    if ($i) { $i | Set-NetIPInterface -InterfaceMetric ([uint32]$env:LINKCLAIM_METRIC) -ErrorAction Stop; 'ok' } else { 'missing' }
    """
    return ps(script, parameters={"LINKCLAIM_INTERFACE_INDEX": str(index), "LINKCLAIM_METRIC": str(metric)})


def find(_data, name):
    for adapter in adapters():
        if adapter["name"].casefold() == name.casefold():
            return adapter
    return None


def is_up(data, name):
    a = find(data, name)
    return a is not None and a["status"] == "up"


# ---------------------------------------------------------------- commands

def cmd_init(args, data):
    ads = adapters()
    if not ads:
        print("no active network adapters found")
        return
    print("network adapters:")
    for i, a in enumerate(ads, 1):
        print(f"  {i}. {a['name']:<30} {a['mac']:<18} {a['status']}")
    p = input("primary adapter name (exact): ").strip()
    s = input("secondary adapter name (exact): ").strip()
    if not find(data, p) or not find(data, s):
        print("error: adapter name not found")
        return
    data["primary"] = p
    data["secondary"] = s
    data["owner"] = None
    save(data)
    log(data, "INIT", f"primary={p} secondary={s}")
    cmd_watch(args, data, once=True)


def cmd_watch(args, data, once=False):
    if not data.get("primary") or not data.get("secondary"):
        print("run 'init' first")
        return
    p, s = data["primary"], data["secondary"]
    print(f"watching: {p} (primary) / {s} (secondary) — Ctrl+C to stop")
    while True:
        p_up = is_up(data, p)
        s_up = is_up(data, s)
        if p_up and data.get("owner") != p and set_metric(p, OWNER_METRIC) == "ok":
            set_metric(s, STANDBY_METRIC)
            data["owner"] = p
            save(data)
            log(data, "CLAIM", f"{p} took ownership (metric {OWNER_METRIC}); {s} standby ({STANDBY_METRIC})")
        elif not p_up and s_up and data.get("owner") != s and set_metric(s, OWNER_METRIC) == "ok":
            data["owner"] = s
            save(data)
            log(data, "FAILOVER", f"{p} down → {s} promoted (metric {OWNER_METRIC})")
        elif not p_up and not s_up and data.get("owner"):
            data["owner"] = None
            save(data)
            log(data, "RELEASE", "both links down — no owner")
        if once:
            break
        time.sleep(POLL)


def cmd_status(args, data):
    if not data.get("primary"):
        print("not configured — run 'init'")
        return
    print(f"{'ROLE':<10} {'ADAPTER':<28} {'MAC':<18} {'LINK':<6} {'METRIC'}")
    for role, name in (("PRIMARY", data["primary"]), ("SECONDARY", data["secondary"])):
        a = find(data, name)
        link = a["status"] if a else "missing"
        mac = a["mac"] if a else "—"
        owner = "OWNER" if data.get("owner") == name else "standby"
        metric = OWNER_METRIC if owner == "OWNER" else STANDBY_METRIC
        print(f"{role:<10} {name:<28} {mac:<18} {link:<6} {metric:<6} {owner}")


def cmd_events(args, data):
    for e in data.get("events", []):
        print(f"{e['time']}  {e['action']:<9} {e['detail']}")


def cmd_claim(args, data):
    name = args.adapter or data.get("primary")
    if not name:
        print("specify adapter or run 'init'")
        return
    other = data.get("secondary") if name == data.get("primary") else data.get("primary")
    if set_metric(name, OWNER_METRIC) != "ok":
        print("error: adapter not found or has no IPv4 interface", file=sys.stderr)
        return
    if other:
        set_metric(other, STANDBY_METRIC)
    data["owner"] = name
    save(data)
    log(data, "CLAIM", f"manual: {name} owns link")


def cmd_release(args, data):
    if data.get("secondary"):
        set_metric(data["secondary"], OWNER_METRIC)
    data["owner"] = data.get("secondary")
    save(data)
    log(data, "RELEASE", f"manual: released to {data.get('secondary')}")


def build_parser():
    p = argparse.ArgumentParser(prog="linkclaim", description="Claim a shared ethernet link by route metric.")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="pick primary/secondary adapters").set_defaults(func=cmd_init)
    sub.add_parser("watch", help="monitor and failover continuously").set_defaults(func=cmd_watch)
    sub.add_parser("status", help="show current ownership").set_defaults(func=cmd_status)
    sub.add_parser("events", help="show claim/failover log").set_defaults(func=cmd_events)
    c = sub.add_parser("claim", help="manually claim an adapter")
    c.add_argument("adapter", nargs="?")
    c.set_defaults(func=cmd_claim)
    sub.add_parser("release", help="manually release to secondary").set_defaults(func=cmd_release)
    return p


def main():
    args = build_parser().parse_args()
    data = load()
    args.func(args, data)


if __name__ == "__main__":
    main()
