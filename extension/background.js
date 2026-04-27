// Chromebook Home Management - service worker.
//
// Responsibilities:
//   1. Poll the local agent for policy updates and apply them:
//      - URL allow/blocklist via declarativeNetRequest dynamic rules.
//      - Extension allow/blocklist via chrome.management.setEnabled().
//   2. Stream activity events (visits, extension installs, policy blocks)
//      back to the agent.
//
// Configuration lives in chrome.storage.sync and is edited from options.html.

const DEFAULTS = {
  agentUrl: "http://127.0.0.1:8766",
  token: "",
  deviceLabel: "",
  pollSeconds: 30,
};

const POLICY_RULE_ID_BASE = 1000;
const MAX_DYNAMIC_RULES = 4000; // Chrome's soft limit for dynamic rules.

async function getConfig() {
  const stored = await chrome.storage.sync.get(DEFAULTS);
  return { ...DEFAULTS, ...stored };
}

async function setBadge(text, color) {
  try {
    await chrome.action.setBadgeText({ text });
    if (color) await chrome.action.setBadgeBackgroundColor({ color });
  } catch (_) {
    // ignore
  }
}

async function postActivity(events) {
  const { agentUrl, token } = await getConfig();
  if (!agentUrl || !token || events.length === 0) return;
  try {
    await fetch(
      `${agentUrl.replace(/\/$/, "")}/api/activity?token=${encodeURIComponent(token)}`,
      {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ events }),
      }
    );
  } catch (err) {
    console.warn("postActivity failed", err);
  }
}

async function fetchPolicy() {
  const { agentUrl, token } = await getConfig();
  if (!agentUrl || !token) return null;
  try {
    const res = await fetch(
      `${agentUrl.replace(/\/$/, "")}/api/policy/public?token=${encodeURIComponent(token)}`
    );
    if (!res.ok) {
      await setBadge("!", "#c0392b");
      return null;
    }
    await setBadge("", "#2ecc71");
    return await res.json();
  } catch (err) {
    await setBadge("!", "#c0392b");
    console.warn("fetchPolicy failed", err);
    return null;
  }
}

function patternToDnrCondition(pattern) {
  // Accept either full URLs, hostnames, or adblock-style patterns.
  const p = pattern.trim();
  if (!p) return null;
  if (p.startsWith("||")) {
    // adblock anchor: ||example.com^ -> urlFilter "||example.com^"
    return { urlFilter: p };
  }
  if (p.includes("://")) {
    return { urlFilter: p };
  }
  // bare hostname -> match any scheme/path
  return { urlFilter: `||${p}^` };
}

async function applyPolicy(policy) {
  // 1) URL block/allowlist via declarativeNetRequest.
  const rules = [];
  let id = POLICY_RULE_ID_BASE;
  const push = (rule) => {
    if (rules.length < MAX_DYNAMIC_RULES) rules.push(rule);
  };

  if (policy.url_allowlist_enforced) {
    // Block everything, then allow specific patterns with higher priority.
    push({
      id: id++,
      priority: 1,
      action: { type: "block" },
      condition: { urlFilter: "*", resourceTypes: ["main_frame"] },
    });
    for (const pat of policy.url_allowlist || []) {
      const cond = patternToDnrCondition(pat);
      if (!cond) continue;
      push({
        id: id++,
        priority: 10,
        action: { type: "allow" },
        condition: { ...cond, resourceTypes: ["main_frame"] },
      });
    }
  } else {
    for (const pat of policy.url_blocklist || []) {
      const cond = patternToDnrCondition(pat);
      if (!cond) continue;
      push({
        id: id++,
        priority: 5,
        action: { type: "block" },
        condition: { ...cond, resourceTypes: ["main_frame", "sub_frame"] },
      });
    }
  }

  const existing = await chrome.declarativeNetRequest.getDynamicRules();
  const removeIds = existing
    .filter((r) => r.id >= POLICY_RULE_ID_BASE && r.id < POLICY_RULE_ID_BASE + MAX_DYNAMIC_RULES)
    .map((r) => r.id);

  await chrome.declarativeNetRequest.updateDynamicRules({
    removeRuleIds: removeIds,
    addRules: rules,
  });

  // 2) Extension allow/blocklist.
  try {
    const exts = await chrome.management.getAll();
    for (const ext of exts) {
      if (ext.id === chrome.runtime.id) continue; // never disable ourselves
      if (ext.type !== "extension") continue;
      let shouldEnable = ext.enabled;
      if ((policy.extension_blocklist || []).includes(ext.id)) {
        shouldEnable = false;
      } else if (
        policy.extension_allowlist_enforced &&
        !(policy.extension_allowlist || []).includes(ext.id)
      ) {
        shouldEnable = false;
      }
      if (ext.enabled !== shouldEnable && ext.mayDisable) {
        await chrome.management.setEnabled(ext.id, shouldEnable);
        await postActivity([
          {
            ts: Date.now() / 1000,
            kind: "policy_block",
            title: shouldEnable ? `Re-enabled extension ${ext.name}` : `Disabled extension ${ext.name}`,
            detail: ext.id,
          },
        ]);
      }
    }
  } catch (err) {
    console.warn("extension policy apply failed", err);
  }
}

async function tick() {
  const policy = await fetchPolicy();
  if (!policy) return;
  await chrome.storage.local.set({ lastPolicy: policy, lastPolicyAt: Date.now() });
  await applyPolicy(policy);
}

async function armAlarm() {
  const { pollSeconds } = await getConfig();
  const minutes = Math.max(pollSeconds, 10) / 60;
  chrome.alarms.create("policyPoll", { periodInMinutes: minutes });
}

chrome.alarms.onAlarm.addListener((a) => {
  if (a.name === "policyPoll") tick();
});

chrome.runtime.onInstalled.addListener(() => { armAlarm(); tick(); });
chrome.runtime.onStartup.addListener(() => { armAlarm(); tick(); });
chrome.storage.onChanged.addListener((changes, area) => {
  if (area === "sync" && changes.pollSeconds) armAlarm();
});

// Log main-frame navigations as "visit" events.
chrome.webNavigation.onCompleted.addListener(async (details) => {
  if (details.frameId !== 0) return;
  const { log_all_visits } = (await chrome.storage.local.get("lastPolicy")).lastPolicy || {
    log_all_visits: true,
  };
  if (!log_all_visits) return;
  let title = "";
  try {
    const tab = await chrome.tabs.get(details.tabId);
    title = tab.title || "";
  } catch (_) {}
  await postActivity([
    {
      ts: details.timeStamp / 1000,
      kind: "visit",
      title: title || details.url,
      detail: details.url,
    },
  ]);
});

// Notify the user when the ruleset blocks a navigation.
chrome.declarativeNetRequest.onRuleMatchedDebug?.addListener(async (info) => {
  if (info.rule.rulesetId === undefined && info.rule.ruleId === undefined) return;
  // onRuleMatchedDebug provides info.request, not info.rule.action
  const { notify_user_on_block } = (await chrome.storage.local.get("lastPolicy")).lastPolicy || {
    notify_user_on_block: true,
  };
  if (notify_user_on_block) {
    chrome.notifications.create({
      type: "basic",
      iconUrl: "icons/icon128.png",
      title: "Blocked by Chromebook Home Management",
      message: info.request.url,
    });
  }
  await postActivity([
    {
      ts: Date.now() / 1000,
      kind: "policy_block",
      title: "URL blocked",
      detail: info.request.url,
    },
  ]);
});

chrome.management.onInstalled.addListener((ext) => {
  postActivity([
    {
      ts: Date.now() / 1000,
      kind: "extension_install",
      title: `Installed: ${ext.name}`,
      detail: `${ext.id} (${ext.type})`,
    },
  ]);
  tick();
});

chrome.management.onUninstalled.addListener((id) => {
  postActivity([
    {
      ts: Date.now() / 1000,
      kind: "extension_install",
      title: `Uninstalled: ${id}`,
      detail: id,
    },
  ]);
});
