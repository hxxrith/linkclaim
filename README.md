# linkclaim

Two network cards. One physical cable. Two machines (or ports) that both want it.

`linkclaim` makes **your** interface the owner of the shared link — by **route metric**, not by disabling anyone's hardware. The other side stays standby with a high metric, so traffic follows you automatically. When your link drops, theirs is promoted; when yours returns, you reclaim it.

Windows only. Python 3.8+, standard library, PowerShell for interface state. No package installs.

---

## The problem

You plug an ethernet cable into port A on your machine. Someone else plugs into port B on theirs — same physical line, same switch. Without coordination, both interfaces are "up" and traffic is ambiguous. `linkclaim` imposes a simple rule:

```
primary up   → primary metric 10 (owner), secondary metric 254 (standby)
primary down → secondary metric 10 (failover)
primary back → reclaim
```

Nobody gets disconnected. Only routing preference changes.

---

## Usage

```bash
# one-time setup — pick the two adapters by exact name
python linkclaim.py init
  network adapters:
    1. Ethernet 2  00:11:22:33:44:55  up
    2. Ethernet 3  AA:BB:CC:DD:EE:FF  up
  primary adapter name (exact): Ethernet 2
  secondary adapter name (exact): Ethernet 3

# run the monitor (or schedule it with Task Scheduler)
python linkclaim.py watch

# inspect
python linkclaim.py status
python linkclaim.py events
```

Manual override:

```bash
python linkclaim.py claim      # take ownership now
python linkclaim.py release    # hand off to secondary
```

---

## Example output

```
$ python linkclaim.py status

ROLE       ADAPTER                      MAC                LINK   METRIC
PRIMARY    Ethernet 2                   00:11:22:33:44:55  up     10     OWNER
SECONDARY  Ethernet 3                   AA:BB:CC:DD:EE:FF  up     254    standby

$ python linkclaim.py events

2026-11-30T02:14:03+00:00  CLAIM     Ethernet 2 took ownership (metric 10); Ethernet 3 standby (254)
2026-11-30T02:15:11+00:00  FAILOVER  Ethernet 2 down → Ethernet 3 promoted (metric 10)
2026-11-30T02:16:02+00:00  CLAIM     Ethernet 2 back → reclaimed
```

---

## How it works

- `Get-CimInstance Win32_NetworkAdapter` reports `NetConnectionStatus` (`2` = up, `7` = down/media disconnected).
- `Set-NetIPInterface -InterfaceMetric N` changes the IPv4 route metric — no admin-required hardware disable, no link flap.
- State and the last 200 events live in `~/.linkclaim.json`.
- `watch` polls every 2 seconds and only writes a change when ownership actually moves (idempotent).

<p align="center">
  <img src="https://img.shields.io/badge/Python-3776AB?style=flat&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/Windows-0078D6?style=flat&logo=windows&logoColor=white" />
  <img src="https://img.shields.io/badge/no%20dependencies-4ade80?style=flat" />
</p>

---

## Project structure

```
linkclaim/
├── linkclaim.py   # CLI + monitor
├── README.md
└── LICENSE        # MIT
```

---

## Roadmap

- [ ] Config file instead of home-dir state
- [ ] Optional PowerShell toast on failover
- [ ] Dry-run mode (`--dry-run`) to preview metric changes
- [ ] Multiple link pairs

---

## Author

**Ahmad Haarith** — cybersecurity student.
[@hxxrith](https://github.com/hxxrith) · [decisionlog](https://github.com/hxxrith/decisionlog) · [quizcit](https://github.com/hxxrith/quizcit)

## License

MIT — see [LICENSE](LICENSE).
