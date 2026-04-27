# Architecture

## Components

```
┌──────────────────────────────────────────────┐      ┌──────────────────────────────────────────────┐
│ HOME COMPUTER                                │      │ PERSONAL CHROMEBOOK                          │
│                                              │      │                                              │
│   ┌────────────────────────────────────────┐ │      │   ChromeOS (host)                            │
│   │ dashboard/  (FastAPI, :8765)           │ │      │   ┌──────────────────────────────────────┐   │
│   │  - Admin-Console-style UI              │ │      │   │ Chrome browser                       │   │
│   │  - Device registry (JSON on disk)      │ │      │   │  └─ Chromebook Home Management ext.  │◄──┼─── applies policy, reports activity
│   │  - WebSocket shell proxy → agent       │ │      │   │                                      │   │
│   │  - Calls agent over HTTPS/HTTP + token │ │      │   └──────────────────────────────────────┘   │
│   └────────────────────────────────────────┘ │      │                                              │
│                   │                          │      │   Crostini (Linux container)                 │
│                   │  bearer token            │      │   ┌──────────────────────────────────────┐   │
│                   ▼                          │      │   │ agent/ (FastAPI, :8766)              │   │
│            Tailscale tunnel                  │◄────►│   │  - /api/status                       │   │
│           (or LAN, or SSH reverse)           │      │   │  - /api/policy (GET/PUT)             │   │
│                                              │      │   │  - /api/activity (GET/POST/DELETE)   │   │
│                                              │      │   │  - /ws/shell  (PTY → bash)           │   │
│                                              │      │   │  - SQLite activity DB                │   │
│                                              │      │   │  - JSON policy file                  │   │
│                                              │      │   └──────────────────────────────────────┘   │
│                                              │      │                                              │
│                                              │      │   Chrome Remote Desktop host                 │
│                                              │      │   (Google's own binary, end-to-end encrypted)│
│                                              │      │                                              │
└──────────────────────────────────────────────┘      └──────────────────────────────────────────────┘
```

## Trust model

- **Shared bearer token**: the agent generates a 43-byte URL-safe random token at first start. The dashboard and the Chrome extension both present this token. Never expose it to the public internet.
- **Transport**: Tailscale (WireGuard) is the recommended transport. The agent defaults to plain HTTP on port 8766 because it is meant to be reached only over a Tailnet or private LAN. If you must expose it over the internet, front it with a reverse proxy (Caddy, nginx, Tailscale Funnel) that terminates TLS.
- **Scope of the agent**: the agent runs as a normal user inside Crostini. It can:
  - See what the Chrome extension reports (sites, installs, blocks).
  - Spawn a PTY in the Crostini container (sudo inside the container works, but does not reach ChromeOS).
  - Read its own config/policy on disk.
- **Scope of the extension**: runs in the Chrome profile. Can read visit history, list installed extensions, enable/disable user-installable extensions, and apply `declarativeNetRequest` rules. Cannot modify enterprise-managed extensions or enforce policies across a reboot if uninstalled.

## Data stored

| Component | What | Where |
|---|---|---|
| Agent | SQLite activity log | `~/.local/share/chromebook-agent/activity.sqlite` |
| Agent | Policy JSON | `~/.local/share/chromebook-agent/policy.json` |
| Agent | Config + pairing token | `~/.local/share/chromebook-agent/config.json` |
| Dashboard | Device registry (JSON) | `~/.local/share/chromebook-dashboard/devices.json` |
| Extension | Pairing config | `chrome.storage.sync` |
| Extension | Last policy snapshot | `chrome.storage.local` |

## Why a client-enforced policy?

Chrome only honors `ExtensionInstallForcelist` / `URLBlocklist` / `URLAllowlist` group policies when the browser profile is **managed** by Google Workspace with a Chrome Enterprise license. On a consumer device, those policies are ignored. The alternatives are:

1. **Self-installed extension using `declarativeNetRequest` + `chrome.management`** (what this repo does).
2. **Family Link / Google Family parental controls** (separate Google product; requires adding the user to a family group, works at the account level).
3. **DNS-level filtering** (e.g. a Pi-hole on your LAN). Complementary to this project.

Option 1 is the only one that gives you fine-grained per-URL, per-extension control without adding the user to a family group.
