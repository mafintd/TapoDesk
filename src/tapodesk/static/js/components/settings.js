/** Settings view: OS Keyring credentials, system preferences, hotkeys, diagnostics. */

import { api } from "../api.js";
import { notify, replaceAllDevices, showToast, state } from "../store.js";
import { esc, formatTimeShort, iconSvg } from "../utils.js";

export function renderSettingsView() {
  const container = document.getElementById("view-settings");
  if (!container || state.activeView !== "settings") return;

  const creds = state.credentials;
  const prefs = state.preferences;
  const hkStatus = state.hotkeysStatus;

  const keyringBadge =
    creds.source === "keyring"
      ? `Stored securely in OS Keyring (${esc(creds.backend_name)})`
      : creds.source === "demo"
      ? "Running in Demo Mode (simulated devices)"
      : creds.source === "env"
      ? "Loaded from TAPODESK_PASSWORD environment variable"
      : creds.source === "memory"
      ? "Session memory only (OS Keyring unavailable)"
      : "No credentials stored yet";

  container.innerHTML = `
    <div class="panel-grid">
      <!-- Account & Keyring -->
      <div class="panel-card">
        <h2>TP-Link Tapo / Kasa Account</h2>
        <p class="panel-desc">Used strictly for local LAN device authentication (KLAP/AES). Your password is never written to config.json.</p>
        <div class="callout ${creds.has_credentials ? "" : "warn"}">
          <strong>Security Status:</strong> ${keyringBadge}
        </div>
        <div class="field">
          <label>Tapo / Kasa Email</label>
          <input id="setEmail" type="email" class="input" placeholder="you@example.com" value="${esc(creds.email || "")}">
        </div>
        <div class="field">
          <label>Password ${creds.has_credentials ? "(leave blank to keep existing)" : ""}</label>
          <input id="setPass" type="password" class="input" placeholder="••••••••">
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:14px;">
          <button type="button" class="btn primary" id="btnSaveCreds">Save Credentials</button>
          <button type="button" class="btn" id="btnTestCreds">Test Connection</button>
          ${creds.has_credentials && !state.demoMode ? `<button type="button" class="btn danger" id="btnClearCreds">Sign Out</button>` : ""}
        </div>
      </div>

      <!-- Desktop & Energy Preferences -->
      <div class="panel-card">
        <h2>Desktop & Energy Preferences</h2>
        <p class="panel-desc">Customize tray behavior, startup launch, polling frequency, and energy cost estimation.</p>

        <div class="check-row">
          <div>
            <div class="title">Keep Running in Background on Close</div>
            <div class="sub">Off (default): exits completely on close (0 MB RAM). On: minimizes to system tray so schedules &amp; global hotkeys stay active.</div>
          </div>
          <label class="switch sm">
            <input type="checkbox" id="prefTray" ${prefs.minimize_to_tray ? "checked" : ""}>
            <span class="switch-track"></span>
          </label>
        </div>

        <div class="check-row">
          <div>
            <div class="title">Launch on OS Startup</div>
            <div class="sub">Start TapoDesk automatically when you log in (${esc(state.os || "Desktop")})</div>
          </div>
          <label class="switch sm">
            <input type="checkbox" id="prefAutostart" ${state.autostartEnabled || prefs.start_on_login ? "checked" : ""}>
            <span class="switch-track"></span>
          </label>
        </div>

        <div class="check-row">
          <div>
            <div class="title">Start Minimized to Tray</div>
            <div class="sub">Launch silently in the tray when started at login</div>
          </div>
          <label class="switch sm">
            <input type="checkbox" id="prefStartMin" ${prefs.start_minimized ? "checked" : ""}>
            <span class="switch-track"></span>
          </label>
        </div>

        <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px;margin-top:12px;">
          <div class="field">
            <label>Poll Interval (s)</label>
            <input id="prefPoll" type="number" min="5" max="120" class="input" value="${prefs.poll_interval_sec ?? 12}">
          </div>
          <div class="field">
            <label>Energy Rate (/kWh)</label>
            <input id="prefRate" type="number" step="0.01" min="0" class="input" value="${prefs.energy_rate_kwh ?? 0.15}">
          </div>
          <div class="field">
            <label>Currency</label>
            <input id="prefCur" type="text" maxlength="6" class="input" value="${esc(prefs.currency || "USD")}">
          </div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button type="button" class="btn primary" id="btnSavePrefs">Save Preferences</button>
          <button type="button" class="btn" id="btnCreateShortcut">Create Desktop Shortcut</button>
        </div>
      </div>

      <!-- Global Hotkeys -->
      <div class="panel-card">
        <h2>Global Hotkeys & CLI Triggers</h2>
        <p class="panel-desc">Trigger scenes or toggle devices even while gaming or working in fullscreen apps.</p>
        ${
          !hkStatus.available
            ? `<div class="callout warn">${esc(hkStatus.reason || "Global hotkeys unavailable in this session.")}<br>
                CLI alternative: <code>tapodesk scene gaming</code></div>`
            : `<div class="callout">Format examples: <code>ctrl+alt+1</code>, <code>ctrl+shift+f1</code>. You can also trigger scenes from Stream Deck or OS shortcuts with <code>tapodesk scene &lt;name&gt;</code>.</div>`
        }
        <div id="hotkeysRows">
          ${state.hotkeys
            .map(
              (hk, idx) => `
            <div class="list-row">
              <div>
                <div class="sub-row-title"><code>${esc(hk.combo)}</code></div>
                <div class="sub-row-meta">${esc(hk.action_type)}: ${esc(hk.label || hk.target_id)}</div>
              </div>
              <button type="button" class="icon-btn" data-del-hk="${idx}" title="Remove">${iconSvg("trash", 14)}</button>
            </div>
          `
            )
            .join("")}
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;margin-top:10px;align-items:end;">
          <div>
            <label style="display:block;font-size:11.5px;color:var(--muted);margin-bottom:4px;">Combo</label>
            <input id="newHkCombo" class="input" placeholder="ctrl+alt+2">
          </div>
          <div>
            <label style="display:block;font-size:11.5px;color:var(--muted);margin-bottom:4px;">Scene</label>
            <select id="newHkTarget" class="input">
              ${state.scenes.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("")}
            </select>
          </div>
          <button type="button" class="btn primary" id="btnAddHk">Add</button>
        </div>
      </div>

      <!-- Diagnostics & Activity -->
      <div class="panel-card">
        <h2>Diagnostics & Activity</h2>
        <p class="panel-desc">TapoDesk v${esc(state.version)} · Export anonymized device capabilities when reporting issues on GitHub.</p>
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;">
          <button type="button" class="btn" id="btnCopyDiag">Copy Anonymized Diagnostics</button>
          <button type="button" class="btn" id="btnReopenWizard">Re-run Setup Wizard</button>
        </div>
        <div class="section-label" style="margin-bottom:8px;">Recent Activity</div>
        <div class="activity-list">
          ${
            state.activity.length === 0
              ? `<div class="activity-item">No recent events recorded yet.</div>`
              : state.activity
                  .map(
                    (a) => `<div class="activity-item">
                      <span class="activity-time">${formatTimeShort(a.ts)}</span>
                      <span>[${esc(a.source)}] ${esc(a.message)}</span>
                    </div>`
                  )
                  .join("")
          }
        </div>
      </div>
    </div>
  `;

  // Credentials handlers
  container.querySelector("#btnSaveCreds").onclick = async () => {
    const email = container.querySelector("#setEmail").value.trim();
    const password = container.querySelector("#setPass").value;
    if (!email) {
      showToast("Please enter an email address");
      return;
    }
    try {
      const res = await api("/api/credentials", "POST", { email, password });
      state.credentials = res.credentials;
      replaceAllDevices(res.devices);
      showToast(res.warning || "Credentials saved securely");
    } catch (err) {
      showToast(err.message);
    }
  };

  container.querySelector("#btnTestCreds").onclick = async () => {
    const email = container.querySelector("#setEmail").value.trim();
    const password = container.querySelector("#setPass").value;
    try {
      showToast("Testing local device authentication...");
      const res = await api("/api/credentials/test", "POST", { email, password });
      showToast(res.message || "Authentication succeeded!");
    } catch (err) {
      showToast(err.message);
    }
  };

  container.querySelector("#btnClearCreds")?.addEventListener("click", async () => {
    try {
      await api("/api/credentials", "DELETE");
      state.credentials = { ...state.credentials, email: "", has_credentials: false, source: "none" };
      notify();
      showToast("Credentials removed from keyring");
    } catch (err) {
      showToast(err.message);
    }
  });

  // Auto-save boolean switches immediately so toggling works without needing Save click
  const savePreferencesPatch = async (patch, successMsg) => {
    try {
      const res = await api("/api/settings", "PUT", patch);
      state.preferences = res.preferences;
      state.autostartEnabled = res.autostart_enabled;
      showToast(res.warning || successMsg);
    } catch (err) {
      showToast(err.message);
      notify();
    }
  };

  container.querySelector("#prefTray").onchange = (e) => {
    const enabled = e.target.checked;
    savePreferencesPatch(
      { minimize_to_tray: enabled },
      enabled
        ? "Background tray mode enabled (minimizes to tray on close)"
        : "Background tray mode off (exits completely on close)"
    );
  };

  container.querySelector("#prefAutostart").onchange = (e) => {
    savePreferencesPatch(
      {
        start_on_login: e.target.checked,
        start_minimized: container.querySelector("#prefStartMin").checked,
      },
      e.target.checked ? "Launch on OS startup enabled" : "Launch on OS startup disabled"
    );
  };

  container.querySelector("#prefStartMin").onchange = (e) => {
    savePreferencesPatch(
      {
        start_on_login: container.querySelector("#prefAutostart").checked,
        start_minimized: e.target.checked,
      },
      "Startup visibility updated"
    );
  };

  // Preferences button (saves all fields including numeric inputs)
  container.querySelector("#btnSavePrefs").onclick = async () => {
    const patch = {
      minimize_to_tray: container.querySelector("#prefTray").checked,
      start_on_login: container.querySelector("#prefAutostart").checked,
      start_minimized: container.querySelector("#prefStartMin").checked,
      poll_interval_sec: Math.max(5, Number(container.querySelector("#prefPoll").value) || 12),
      energy_rate_kwh: Math.max(0, Number(container.querySelector("#prefRate").value) || 0.15),
      currency: container.querySelector("#prefCur").value.trim() || "USD",
    };
    await savePreferencesPatch(patch, "Preferences saved");
  };

  container.querySelector("#btnCreateShortcut").onclick = async () => {
    try {
      const res = await api("/api/shortcut", "POST");
      showToast(res.message || "Desktop shortcut created");
    } catch (err) {
      showToast(err.message);
    }
  };

  // Hotkeys handlers
  container.querySelector("#btnAddHk").onclick = async () => {
    const combo = container.querySelector("#newHkCombo").value.trim().toLowerCase();
    const target_id = container.querySelector("#newHkTarget").value;
    if (!combo || !target_id) return;
    const sc = state.scenes.find((s) => s.id === target_id);
    const updated = [
      ...state.hotkeys,
      { combo, action_type: "scene", target_id, label: sc ? sc.name : target_id },
    ];
    try {
      const res = await api("/api/hotkeys", "PUT", { hotkeys: updated });
      state.hotkeys = res.hotkeys;
      state.hotkeysStatus = res.status;
      notify();
      showToast(`Hotkey '${combo}' registered`);
    } catch (err) {
      showToast(err.message);
    }
  };

  container.querySelectorAll("[data-del-hk]").forEach((btn) => {
    btn.onclick = async () => {
      const idx = Number(btn.dataset.delHk);
      const updated = state.hotkeys.filter((_, i) => i !== idx);
      try {
        const res = await api("/api/hotkeys", "PUT", { hotkeys: updated });
        state.hotkeys = res.hotkeys;
        notify();
        showToast("Hotkey removed");
      } catch (err) {
        showToast(err.message);
      }
    };
  });

  // Diagnostics & Onboarding
  container.querySelector("#btnCopyDiag").onclick = async () => {
    try {
      const res = await api("/api/diagnostics");
      const json = JSON.stringify(res.diagnostics, null, 2);
      if (navigator.clipboard) {
        await navigator.clipboard.writeText(json);
        showToast("Anonymized diagnostics copied to clipboard");
      } else {
        showToast("Diagnostics generated (clipboard unavailable)");
      }
    } catch (err) {
      showToast(err.message);
    }
  };

  container.querySelector("#btnReopenWizard").onclick = () => {
    window.dispatchEvent(new CustomEvent("tapodesk:open-onboarding"));
  };
}
