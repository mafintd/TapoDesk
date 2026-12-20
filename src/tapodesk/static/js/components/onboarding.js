/** 3-step first-run onboarding wizard with Third-Party Compatibility guidance. */

import { api } from "../api.js";
import { closeModal, notify, openModal, replaceAllDevices, showToast, state } from "../store.js";
import { esc } from "../utils.js";

export function openOnboardingWizard() {
  let step = 1;
  let discoveredCount = 0;

  const renderStep = () => {
    const dots = [1, 2, 3]
      .map((n) => `<span class="step-dot ${n <= step ? "active" : ""}"></span>`)
      .join("");

    if (step === 1) {
      openModal(
        `
        <div class="step-dots">${dots}</div>
        <div class="modal-head">
          <h2>Welcome to TapoDesk</h2>
          <button class="icon-btn" id="wizClose">&times;</button>
        </div>
        <p class="modal-desc">Control all your TP-Link Tapo & Kasa smart lights, plugs, strips, switches, and hubs 100% locally over your LAN.</p>
        <div class="callout">
          <strong>Before connecting, check one setting in the Tapo mobile app:</strong><br>
          Open Tapo on your phone → <strong>Me</strong> → <strong>Third-Party Services</strong> → enable <strong>Third-Party Compatibility</strong>.
        </div>
        <p style="font-size:12.5px;color:var(--muted);">
          Your TP-Link credentials are stored securely in your operating system's Keyring and are never sent to any third-party server.
        </p>
        <div class="modal-footer">
          <button class="btn" id="wizSkip" type="button">Skip for Now</button>
          <button class="btn primary" id="wizNext1" type="button">Continue →</button>
        </div>
      `,
        {
          onMount: (root) => {
            root.querySelector("#wizClose").onclick = closeModal;
            root.querySelector("#wizSkip").onclick = async () => {
              await api("/api/onboarding/complete", "POST");
              state.onboardingCompleted = true;
              notify();
              closeModal();
            };
            root.querySelector("#wizNext1").onclick = () => {
              step = 2;
              renderStep();
            };
          },
        }
      );
      return;
    }

    if (step === 2) {
      openModal(
        `
        <div class="step-dots">${dots}</div>
        <div class="modal-head">
          <h2>Connect Tapo / Kasa Account</h2>
          <button class="icon-btn" id="wizClose">&times;</button>
        </div>
        <p class="modal-desc">Required for local KLAP encryption with modern Tapo firmware.</p>
        <div class="field">
          <label>Email Address</label>
          <input id="wizEmail" type="email" class="input" placeholder="you@example.com" value="${esc(state.credentials.email || "")}">
        </div>
        <div class="field">
          <label>Password</label>
          <input id="wizPass" type="password" class="input" placeholder="Your TP-Link Tapo password">
        </div>
        <div class="modal-footer" style="justify-content:space-between;">
          <button class="btn" id="wizBack2" type="button">← Back</button>
          <button class="btn primary" id="wizSave2" type="button">Save & Continue →</button>
        </div>
      `,
        {
          onMount: (root) => {
            root.querySelector("#wizClose").onclick = closeModal;
            root.querySelector("#wizBack2").onclick = () => {
              step = 1;
              renderStep();
            };
            root.querySelector("#wizSave2").onclick = async () => {
              const email = root.querySelector("#wizEmail").value.trim();
              const password = root.querySelector("#wizPass").value;
              if (!email) {
                showToast("Please enter your email address");
                return;
              }
              const btn = root.querySelector("#wizSave2");
              btn.disabled = true;
              btn.textContent = "Saving...";
              try {
                const res = await api("/api/credentials", "POST", { email, password });
                state.credentials = res.credentials;
                replaceAllDevices(res.devices);
                if (res.warning) showToast(res.warning);
                step = 3;
                renderStep();
              } catch (err) {
                showToast(err.message);
                btn.disabled = false;
                btn.textContent = "Save & Continue →";
              }
            };
          },
        }
      );
      return;
    }

    openModal(
      `
      <div class="step-dots">${dots}</div>
      <div class="modal-head">
        <h2>Discover Local Devices</h2>
        <button class="icon-btn" id="wizClose">&times;</button>
      </div>
      <p class="modal-desc">Scan your Wi-Fi / LAN network to automatically import your Tapo and Kasa devices.</p>
      <div style="text-align:center;padding:18px 0;">
        <button type="button" class="btn primary" id="wizScanBtn">Scan Local Network</button>
        <p id="wizScanResult" style="margin-top:12px;font-size:12.5px;color:var(--muted);">
          ${discoveredCount ? `Found ${discoveredCount} device(s) on your network!` : "Make sure this computer is on the same Wi-Fi/LAN as your smart devices."}
        </p>
      </div>
      <div class="modal-footer" style="justify-content:space-between;">
        <button class="btn" id="wizBack3" type="button">← Back</button>
        <button class="btn primary" id="wizFinish" type="button">Finish Setup</button>
      </div>
    `,
      {
        onMount: (root) => {
          root.querySelector("#wizClose").onclick = closeModal;
          root.querySelector("#wizBack3").onclick = () => {
            step = 2;
            renderStep();
          };
          root.querySelector("#wizScanBtn").onclick = async () => {
            const btn = root.querySelector("#wizScanBtn");
            const out = root.querySelector("#wizScanResult");
            btn.disabled = true;
            btn.textContent = "Scanning LAN...";
            try {
              const res = await api("/api/devices/discover", "POST");
              discoveredCount = res.found_count || 0;
              replaceAllDevices(res.devices);
              out.textContent =
                discoveredCount > 0
                  ? `Found ${discoveredCount} device(s)! You can organize them into rooms on the dashboard.`
                  : "No devices responded to broadcast discovery. You can still add devices manually by IP.";
            } catch (err) {
              out.textContent = err.message;
            } finally {
              btn.disabled = false;
              btn.textContent = "Scan Again";
            }
          };
          root.querySelector("#wizFinish").onclick = async () => {
            await api("/api/onboarding/complete", "POST");
            state.onboardingCompleted = true;
            notify();
            closeModal();
            showToast("TapoDesk is ready!");
          };
        },
      }
    );
  };

  renderStep();
}
