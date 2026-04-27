const DEFAULTS = {
  agentUrl: "http://127.0.0.1:8766",
  token: "",
  deviceLabel: "",
  pollSeconds: 30,
};

const $ = (id) => document.getElementById(id);

async function load() {
  const v = await chrome.storage.sync.get(DEFAULTS);
  $("agentUrl").value = v.agentUrl || DEFAULTS.agentUrl;
  $("token").value = v.token || "";
  $("deviceLabel").value = v.deviceLabel || "";
  $("pollSeconds").value = v.pollSeconds || DEFAULTS.pollSeconds;
}

function show(msg, ok) {
  const el = $("status");
  el.textContent = msg;
  el.hidden = false;
  el.className = "status " + (ok ? "ok" : "err");
}

async function save() {
  const agentUrl = $("agentUrl").value.trim().replace(/\/$/, "");
  const token = $("token").value.trim();
  const deviceLabel = $("deviceLabel").value.trim();
  const pollSeconds = Math.max(15, Math.min(600, parseInt($("pollSeconds").value, 10) || 30));

  await chrome.storage.sync.set({ agentUrl, token, deviceLabel, pollSeconds });

  // Test the connection.
  try {
    const res = await fetch(
      `${agentUrl}/api/policy/public?token=${encodeURIComponent(token)}`
    );
    if (!res.ok) {
      show(`Connection failed: HTTP ${res.status}`, false);
      return;
    }
    await res.json();
    show("Connected. Policy will be applied within 30s.", true);
  } catch (err) {
    show(`Connection failed: ${err.message}`, false);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  load();
  $("save").addEventListener("click", save);
});
