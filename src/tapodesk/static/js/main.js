/** TapoDesk main frontend entry point and WebSocket live sync. */

import { api } from "./api.js";
import { openAddDeviceModal, renderDeviceGrid } from "./components/device_card.js";
import { openOnboardingWizard } from "./components/onboarding.js";
import { openRoomsModal, renderRoomsBar, toggleActiveRoomPower } from "./components/rooms.js";
import { openCaptureSceneModal, renderScenes } from "./components/scenes.js";
import { renderSchedulesView } from "./components/schedules.js";
import { renderSettingsView } from "./components/settings.js";
import { hydrateStatus, notify, replaceAllDevices, showToast, state, subscribe, upsertDeviceState } from "./store.js";

function renderHeaderStatus() {
  const demoPill = document.getElementById("demoPill");
  const dot = document.getElementById("statusDot");
  const txt = document.getElementById("statusText");
  const banner = document.getElementById("setupBanner");

  demoPill.classList.toggle("hidden", !state.demoMode);
  const onlineCount = state.devices.filter((d) => d.online).length;
  if (onlineCount > 0) {
    dot.className = "status-dot ok";
    txt.textContent = `${onlineCount}/${state.devices.length} device${state.devices.length === 1 ? "" : "s"} online on LAN`;
  } else if (state.devices.length > 0) {
    dot.className = "status-dot";
    txt.textContent = `0/${state.devices.length} online`;
  } else {
    dot.className = "status-dot";
    txt.textContent = "No devices configured";
  }

  const showBanner = !state.demoMode && !state.credentials.has_credentials;
  banner.classList.toggle("hidden", !showBanner);
}

function renderAll(scope = "all") {
  renderHeaderStatus();

  // Never wipe out Settings or Schedules form inputs during background device polling!
  if (scope === "devices") {
    if (state.activeView === "dashboard") {
      renderRoomsBar();
      renderDeviceGrid();
    }
    return;
  }

  // View visibility
  ["dashboard", "schedules", "settings"].forEach((view) => {
    document.getElementById(`view-${view}`)?.classList.toggle("hidden", state.activeView !== view);
  });
  document.querySelectorAll(".nav-pill").forEach((pill) => {
    pill.classList.toggle("active", pill.dataset.view === state.activeView);
  });

  if (state.activeView === "dashboard") {
    renderScenes();
    renderRoomsBar();
    renderDeviceGrid();
  } else if (state.activeView === "schedules") {
    renderSchedulesView();
  } else if (state.activeView === "settings") {
    renderSettingsView();
  }
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws`);

  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === "device_updated" && msg.data?.device) {
        upsertDeviceState(msg.data.device);
      } else if (msg.type === "devices_snapshot" && msg.data?.devices) {
        replaceAllDevices(msg.data.devices);
      } else if (msg.type === "scene_applied") {
        if (msg.data?.devices) replaceAllDevices(msg.data.devices);
        if (msg.data?.scene?.name) showToast(`Scene '${msg.data.scene.name}' applied`);
      } else if (msg.type === "schedule_triggered") {
        if (msg.data?.devices) replaceAllDevices(msg.data.devices);
        if (msg.data?.schedule?.name) showToast(`Schedule '${msg.data.schedule.name}' triggered`);
      } else if (msg.type === "energy_updated" && msg.data?.device_id) {
        const d = state.devices.find((x) => x.id === msg.data.device_id);
        if (d) {
          d.energy = msg.data.energy;
          notify();
        }
      } else if (msg.type === "toast" && msg.data?.message) {
        showToast(msg.data.message);
      } else if (msg.type === "navigate" && msg.data?.view) {
        state.activeView = msg.data.view;
        notify();
      }
    } catch {
      // Ignore malformed frames
    }
  };

  ws.onclose = () => {
    setTimeout(connectWebSocket, 3000);
  };
}

function bindGlobalControls() {
  document.querySelectorAll(".nav-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.activeView = pill.dataset.view;
      notify();
    });
  });

  document.getElementById("btnDiscover")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = "Scanning...";
    try {
      const res = await api("/api/devices/discover", "POST");
      replaceAllDevices(res.devices);
      showToast(`Scan complete (${res.found_count} device${res.found_count === 1 ? "" : "s"} found)`);
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "Scan Network";
    }
  });

  document.getElementById("btnRefresh")?.addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    try {
      const res = await api("/api/devices?refresh=1");
      replaceAllDevices(res.devices);
      showToast("Devices refreshed");
    } catch (err) {
      showToast(err.message);
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("btnAddDevice")?.addEventListener("click", openAddDeviceModal);
  document.getElementById("btnCaptureScene")?.addEventListener("click", openCaptureSceneModal);
  document.getElementById("btnManageRooms")?.addEventListener("click", openRoomsModal);
  document.getElementById("btnRoomOn")?.addEventListener("click", () => toggleActiveRoomPower(true));
  document.getElementById("btnRoomOff")?.addEventListener("click", () => toggleActiveRoomPower(false));
  document.getElementById("btnOpenOnboarding")?.addEventListener("click", openOnboardingWizard);
  window.addEventListener("tapodesk:open-onboarding", openOnboardingWizard);

  document.getElementById("deviceSearch")?.addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    renderDeviceGrid();
  });
}

async function init() {
  subscribe(renderAll);
  bindGlobalControls();

  try {
    const status = await api("/api/status");
    hydrateStatus(status);
    connectWebSocket();

    if (!state.onboardingCompleted && !state.demoMode) {
      openOnboardingWizard();
    }

    // Trigger live device refresh after instant cached render
    const fresh = await api("/api/devices?refresh=1");
    replaceAllDevices(fresh.devices);
  } catch (err) {
    showToast(`Server error: ${err.message}`);
  }
}

init();
