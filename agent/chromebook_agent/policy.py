"""Policy store: URL / app / extension allow- and blocklists.

The policy is read by the Chrome extension on a short polling interval and
enforced client-side (since a non-enterprise Chromebook cannot honor real
admin policies).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Policy:
    """Client-enforced policy for the paired Chromebook."""

    version: int = 1
    url_blocklist: list[str] = field(default_factory=list)  # e.g. "||example.com^"
    url_allowlist: list[str] = field(default_factory=list)
    extension_blocklist: list[str] = field(default_factory=list)  # extension IDs
    extension_allowlist: list[str] = field(default_factory=list)
    app_blocklist: list[str] = field(default_factory=list)  # Chrome app IDs
    # When enforced==True the extension disables any extension not in extension_allowlist.
    # When False it only acts on extension_blocklist.
    extension_allowlist_enforced: bool = False
    url_allowlist_enforced: bool = False
    log_all_visits: bool = True
    notify_user_on_block: bool = True


class PolicyStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        if not self.path.exists():
            self.save(Policy())

    def load(self) -> Policy:
        if not self.path.exists():
            return Policy()
        data = json.loads(self.path.read_text())
        return Policy(**data)

    def save(self, policy: Policy) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # bump version on every save so the extension can detect updates
        policy.version = self.load().version + 1 if self.path.exists() else 1
        self.path.write_text(json.dumps(asdict(policy), indent=2))
