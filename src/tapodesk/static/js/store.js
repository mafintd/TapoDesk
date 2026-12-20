/** Lightweight reactive client state, modal manager, and toast notifications. */

export const state = {
  version: "1.0.0",
  demoMode: false,
  os: "",
  onboardingCompleted: true,
  credentials: { email: "", has_credentials: false, backend_available: true, backend_name: "", source: "none" },
  preferences: {},
  autostartEnabled: false,
  hotkeysStatus: { available: true, wayland: false, reason: null },
  rooms: [],
  scenes: [],
  schedules: [],
  hotkeys: [],
  devices: [],
  activity: [],

  // UI state
  activeView: "dashboard",
  activeRoomId: "all",
  searchQuery: "",
  cardTabs: {}, // device_id -> 'color' | 'temp' | 'effects'
};

const listeners = new Set();

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function notify(scope = "all") {
  for (const fn of listeners) fn(scope);
}

export function hydrateStatus(payload) {
  state.version = payload.version || state.version;
  state.demoMode = Boolean(payload.demo_mode);
  state.os = payload.os || "";
  state.onboardingCompleted = Boolean(payload.onboarding_completed);
  state.credentials = payload.credentials || state.credentials;
  state.preferences = payload.preferences || state.preferences;
  state.autostartEnabled = Boolean(payload.autostart_enabled);
  state.hotkeysStatus = payload.hotkeys_status || state.hotkeysStatus;
  state.rooms = payload.rooms || [];
  state.scenes = payload.scenes || [];
  state.schedules = payload.schedules || [];
  state.hotkeys = payload.hotkeys || [];
  state.devices = payload.devices || [];
  state.activity = payload.activity || [];
  notify();
}

export function upsertDeviceState(device) {
  if (!device || !device.id) return;
  const idx = state.devices.findIndex((d) => d.id === device.id);
  if (idx >= 0) {
    state.devices[idx] = device;
  } else {
    state.devices.push(device);
  }
  state.devices.sort((a, b) => (a.order ?? 9999) - (b.order ?? 9999));
  notify("devices");
}

export function replaceAllDevices(devices) {
  state.devices = (devices || []).slice().sort((a, b) => (a.order ?? 9999) - (b.order ?? 9999));
  notify("devices");
}

let toastTimer = null;
export function showToast(message) {
  const el = document.getElementById("toast");
  if (!el) return;
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2800);
}

export function openModal(html, { wide = false, onMount = null } = {}) {
  const backdrop = document.getElementById("modalBackdrop");
  const content = document.getElementById("modalContent");
  content.className = `modal${wide ? " wide" : ""}`;
  content.innerHTML = html;
  backdrop.classList.add("open");
  if (onMount) onMount(content);
}

export function closeModal() {
  const backdrop = document.getElementById("modalBackdrop");
  backdrop.classList.remove("open");
}

// Close modal on backdrop click or Escape
document.getElementById("modalBackdrop")?.addEventListener("click", (e) => {
  if (e.target.id === "modalBackdrop") closeModal();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeModal();
});
