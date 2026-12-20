/** Capability-driven device card renderer, drag-and-drop reorder, and device modals. */

import { api } from "../api.js";
import { closeModal, notify, openModal, replaceAllDevices, showToast, state, upsertDeviceState } from "../store.js";
import {
  SWATCHES,
  debounce,
  esc,
  formatRemaining,
  hexToHsv,
  hsvToCss,
  hsvToHex,
  iconSvg,
  kelvinToCss,
} from "../utils.js";
import { openEnergyModal } from "./energy_chart.js";

function getCardLightTab(d) {
  const light = d.light;
  if (!light) return null;
  const available = [];
  if (light.is_color) available.push("color");
  if (light.is_color_temp) available.push("temp");
  if ((light.effects || []).length > 0) available.push("effects");
  if (available.length === 0) return null;

  const saved = state.cardTabs[d.id];
  if (saved && available.includes(saved)) return saved;
  if (light.effect_active && available.includes("effects")) return "effects";
  if (light.mode === "color" && available.includes("color")) return "color";
  if (light.mode === "temp" && available.includes("temp")) return "temp";
  return available[0];
}

function getGlowColor(d, tab) {
  if (d.light) {
    if (tab === "effects" || d.light.effect_active) return "#a855f7";
    if (tab === "color" || d.light.mode === "color") return hsvToCss(d.light.hsv[0], d.light.hsv[1]);
    return kelvinToCss(d.light.color_temp || 4000);
  }
  if (d.device_type === "plug" || d.device_type === "power_strip") return "#34d399";
  return "#6c8cff";
}

function renderLightSection(d, tab) {
  const l = d.light;
  if (!l) return "";
  const tabs = [];
  if (l.is_color) tabs.push({ id: "color", label: "Color" });
  if (l.is_color_temp) tabs.push({ id: "temp", label: "White" });
  if ((l.effects || []).length > 0) tabs.push({ id: "effects", label: "Effects" });

  const briHtml = l.is_dimmable
    ? `<div>
        <div class="control-label">
          <span>Brightness</span>
          <span data-bri-lbl>${l.brightness}%</span>
        </div>
        <input type="range" min="1" max="100" value="${l.brightness}" data-action="brightness">
      </div>`
    : "";

  const tabsHtml =
    tabs.length > 1
      ? `<div class="seg-tabs">
          ${tabs
            .map(
              (t) => `<button type="button" class="seg-tab ${tab === t.id ? "active" : ""}" data-tab="${t.id}">${t.label}</button>`
            )
            .join("")}
        </div>`
      : "";

  let panelHtml = "";
  if (tab === "color") {
    const currentHex = hsvToHex(l.hsv[0], l.hsv[1], Math.max(60, l.hsv[2] || 100));
    panelHtml = `
      <div class="swatches">
        ${SWATCHES.map(
          (sw) => `<button type="button" class="swatch" title="${sw.name}" style="background:${sw.hex}" data-swatch-h="${sw.h}" data-swatch-s="${sw.s}"></button>`
        ).join("")}
        <label class="color-custom" title="Custom RGB color">
          Custom
          <input type="color" value="${currentHex}" data-action="custom-color">
        </label>
      </div>
    `;
  } else if (tab === "temp") {
    const [minK, maxK] = l.temp_range || [2500, 6500];
    panelHtml = `
      <div>
        <div class="control-label">
          <span>Color Temperature</span>
          <span data-tmp-lbl>${l.color_temp}K</span>
        </div>
        <input type="range" class="temp-slider" min="${minK}" max="${maxK}" step="100" value="${l.color_temp}" data-action="temp">
        <div class="pill-row">
          <button type="button" class="pill" data-quick-temp="2700">Warm 2700K</button>
          <button type="button" class="pill" data-quick-temp="4000">Neutral 4000K</button>
          <button type="button" class="pill" data-quick-temp="6500">Daylight 6500K</button>
        </div>
      </div>
    `;
  } else if (tab === "effects") {
    panelHtml = `
      <div>
        <div class="pill-row" style="margin-top:0;">
          ${(l.effects || [])
            .map(
              (eff) => `<button type="button" class="pill ${l.active_effect === eff ? "active" : ""}" data-effect="${esc(eff)}">${esc(eff)}</button>`
            )
            .join("")}
          ${
            l.effect_active
              ? `<button type="button" class="pill" data-effect="">Stop Effect</button>`
              : ""
          }
        </div>
      </div>
    `;
  }

  return briHtml + tabsHtml + panelHtml;
}

function renderEnergySection(d) {
  const e = d.energy;
  if (!e) return "";
  return `
    <div class="energy-strip" data-open-energy title="View energy history chart">
      <div class="energy-stat">
        <span class="val">${e.current_w} W</span>
        <span class="lbl">Live Power</span>
      </div>
      <div class="energy-stat">
        <span class="val">${e.today_kwh} kWh</span>
        <span class="lbl">Today</span>
      </div>
      <div class="energy-stat">
        <span class="val">${e.month_kwh} kWh</span>
        <span class="lbl">This Month · Chart ›</span>
      </div>
    </div>
  `;
}

function renderChildrenSection(d) {
  const kids = d.children || [];
  if (kids.length === 0) return "";

  return `
    <div class="sub-list">
      ${kids
        .map((c) => {
          const sensorHtml = (c.sensors || []).length
            ? `<div class="sensor-chips">
                ${c.sensors
                  .map((s) => {
                    const alertCls =
                      (s.kind === "contact" && s.value === "Open") ||
                      (s.kind === "motion" && s.value === "Detected") ||
                      (s.kind === "water_leak" && s.value === "Leak Detected")
                        ? "alert"
                        : s.kind === "battery" && Number(s.value) > 50
                        ? "good"
                        : "";
                    return `<span class="sensor-chip ${alertCls}">${esc(s.name)}: ${esc(s.value)}${esc(s.unit || "")}</span>`;
                  })
                  .join("")}
              </div>`
            : "";

          return `
            <div class="sub-row" style="flex-direction:column;align-items:stretch;">
              <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;">
                <div>
                  <div class="sub-row-title">${esc(c.name)}</div>
                  ${c.model ? `<div class="sub-row-meta">${esc(c.model)}</div>` : ""}
                </div>
                ${
                  c.has_power
                    ? `<label class="switch sm">
                        <input type="checkbox" data-child-power="${esc(c.id)}" ${c.is_on ? "checked" : ""}>
                        <span class="switch-track"></span>
                      </label>`
                    : ""
                }
              </div>
              ${sensorHtml}
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

function renderAlarmSection(d) {
  if (!d.alarm) return "";
  const sounds = d.alarm.sounds || [];
  return `
    <div class="alarm-bar">
      <select class="input" data-alarm-sound>
        ${sounds.length ? sounds.map((s) => `<option value="${esc(s)}">${esc(s)}</option>`).join("") : `<option value="">Default Chime</option>`}
      </select>
      <button type="button" class="btn sm ${d.alarm.active ? "danger" : ""}" data-alarm-toggle="${d.alarm.active ? "0" : "1"}">
        ${iconSvg("bell", 14)} ${d.alarm.active ? "Stop" : "Ring"}
      </button>
    </div>
  `;
}

function renderGenericFeatures(d) {
  const feats = d.features || [];
  if (feats.length === 0) return "";
  return `
    <div class="sub-list">
      ${feats
        .map((f) => {
          if (f.type === "binary" && f.writable) {
            return `<div class="sub-row">
              <span class="sub-row-title">${esc(f.name)}</span>
              <label class="switch sm">
                <input type="checkbox" data-feat-bin="${esc(f.id)}" ${f.value ? "checked" : ""}>
                <span class="switch-track"></span>
              </label>
            </div>`;
          }
          if (f.type === "number" && f.writable) {
            return `<div class="sub-row" style="flex-direction:column;align-items:stretch;">
              <div class="control-label"><span>${esc(f.name)}</span><span>${esc(f.value)}${esc(f.unit)}</span></div>
              <input type="range" min="${f.min ?? 0}" max="${f.max ?? 100}" value="${f.value ?? 0}" data-feat-num="${esc(f.id)}">
            </div>`;
          }
          if (f.type === "choice" && f.writable && f.choices?.length) {
            return `<div class="sub-row">
              <span class="sub-row-title">${esc(f.name)}</span>
              <select class="input" style="max-width:155px;" data-feat-choice="${esc(f.id)}">
                ${f.choices.map((c) => `<option value="${esc(c)}" ${c === f.value ? "selected" : ""}>${esc(c)}</option>`).join("")}
              </select>
            </div>`;
          }
          return `<div class="sub-row">
            <span class="sub-row-title">${esc(f.name)}</span>
            <span class="sub-row-meta">${esc(f.value)}${esc(f.unit)}</span>
          </div>`;
        })
        .join("")}
    </div>
  `;
}

let draggedId = null;

export function renderDeviceGrid() {
  const grid = document.getElementById("deviceGrid");
  if (!grid) return;

  const q = state.searchQuery.trim().toLowerCase();
  const visible = state.devices.filter((d) => {
    if (state.activeRoomId !== "all" && d.room_id !== state.activeRoomId) return false;
    if (q) {
      const hay = `${d.name} ${d.model} ${d.ip} ${d.device_type}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  if (visible.length === 0) {
    grid.innerHTML = `
      <div class="empty-state" style="grid-column:1/-1;">
        <h3>${state.devices.length === 0 ? "No devices added yet" : "No matching devices"}</h3>
        <p>${
          state.devices.length === 0
            ? "Scan your local network to discover TP-Link Tapo & Kasa devices automatically, or add a device manually by IP."
            : "Try switching rooms or clearing the filter."
        }</p>
        ${
          state.devices.length === 0
            ? `<button type="button" class="btn primary" id="emptyScanBtn">Scan Local Network</button>`
            : ""
        }
      </div>
    `;
    grid.querySelector("#emptyScanBtn")?.addEventListener("click", () => {
      document.getElementById("btnDiscover")?.click();
    });
    return;
  }

  grid.innerHTML = "";
  for (const d of visible) {
    const tab = getCardLightTab(d);
    const glow = getGlowColor(d, tab);
    const activeVisual = d.online && (d.is_on || d.device_type === "hub");
    const card = document.createElement("article");
    card.className = `card ${activeVisual ? "is-on" : ""}`;
    card.draggable = true;
    card.dataset.devId = d.id;

    const timerBadge =
      d.sleep_timer && d.sleep_timer.remaining_sec > 0
        ? `<span class="timer-chip" title="Sleep timer">${iconSvg("clock", 11)} ${formatRemaining(d.sleep_timer.remaining_sec)}</span>`
        : "";

    const subtitle = d.online
      ? `${esc(d.model)} · ${esc(d.ip)}`
      : esc(d.error || "Offline");
    const rssiTitle = d.rssi ? `Wi-Fi RSSI: ${d.rssi} dBm` : "";

    card.innerHTML = `
      <div class="card-glow" style="background:${glow}"></div>
      <div class="card-head">
        <div class="dev-identity">
          <span class="drag-grip" title="Drag to reorder">${iconSvg("grip", 14)}</span>
          <div class="dev-icon" style="${activeVisual ? `border-color:${glow};color:${glow};box-shadow:0 0 18px ${glow}38` : ""}">
            ${iconSvg(d.device_type, 20)}
          </div>
          <div class="dev-text">
            <div class="dev-name-row">
              <span class="dev-name">${esc(d.name)}</span>
              ${timerBadge}
            </div>
            <div class="dev-sub ${d.online ? "" : "err"}" title="${esc(rssiTitle)}">${subtitle}</div>
          </div>
        </div>
        <div class="card-head-right">
          ${d.has_power ? `<button type="button" class="icon-btn ${d.sleep_timer ? "active" : ""}" data-open-timer title="Sleep timer">${iconSvg("clock", 15)}</button>` : ""}
          <button type="button" class="icon-btn" data-edit-dev title="Edit device">${iconSvg("edit", 14)}</button>
          ${
            d.has_power
              ? `<label class="switch">
                  <input type="checkbox" data-action="power" ${d.is_on ? "checked" : ""} ${d.online ? "" : "disabled"}>
                  <span class="switch-track"></span>
                </label>`
              : ""
          }
        </div>
      </div>

      <div class="card-body ${d.online ? "" : "disabled"}">
        ${renderLightSection(d, tab)}
        ${renderEnergySection(d)}
        ${renderAlarmSection(d)}
        ${renderChildrenSection(d)}
        ${renderGenericFeatures(d)}
      </div>
    `;

    bindCardEvents(card, d);
    grid.appendChild(card);
  }
}

function bindCardEvents(card, d) {
  // Drag and drop reorder
  card.addEventListener("dragstart", (e) => {
    draggedId = d.id;
    card.classList.add("dragging");
    e.dataTransfer.effectAllowed = "move";
  });
  card.addEventListener("dragend", () => {
    draggedId = null;
    card.classList.remove("dragging");
    document.querySelectorAll(".card.drag-over").forEach((c) => c.classList.remove("drag-over"));
  });
  card.addEventListener("dragover", (e) => {
    if (!draggedId || draggedId === d.id) return;
    e.preventDefault();
    card.classList.add("drag-over");
  });
  card.addEventListener("dragleave", () => card.classList.remove("drag-over"));
  card.addEventListener("drop", async (e) => {
    e.preventDefault();
    card.classList.remove("drag-over");
    if (!draggedId || draggedId === d.id) return;
    const ids = state.devices.map((x) => x.id);
    const fromIdx = ids.indexOf(draggedId);
    const toIdx = ids.indexOf(d.id);
    if (fromIdx < 0 || toIdx < 0) return;
    ids.splice(fromIdx, 1);
    ids.splice(toIdx, 0, draggedId);
    try {
      const res = await api("/api/devices/reorder", "POST", { ids });
      replaceAllDevices(res.devices);
    } catch (err) {
      showToast(err.message);
    }
  });

  // Header actions
  card.querySelectorAll("[data-open-energy]").forEach((el) => {
    el.addEventListener("click", () => openEnergyModal(d));
  });
  card.querySelector("[data-open-timer]")?.addEventListener("click", () => openSleepTimerModal(d));
  card.querySelector("[data-edit-dev]")?.addEventListener("click", () => openEditDeviceModal(d));

  // Power
  card.querySelector('[data-action="power"]')?.addEventListener("change", async (e) => {
    const on = e.target.checked;
    try {
      const res = await api(`/api/devices/${encodeURIComponent(d.id)}/power`, "POST", { on });
      upsertDeviceState(res.device);
    } catch (err) {
      showToast(err.message);
      notify();
    }
  });

  // Brightness
  const briInput = card.querySelector('[data-action="brightness"]');
  if (briInput) {
    briInput.addEventListener("input", (e) => {
      const val = Number(e.target.value);
      const lbl = card.querySelector("[data-bri-lbl]");
      if (lbl) lbl.textContent = `${val}%`;
      debounce(`bri-${d.id}`, async () => {
        try {
          const res = await api(`/api/devices/${encodeURIComponent(d.id)}/brightness`, "POST", { brightness: val });
          upsertDeviceState(res.device);
        } catch (err) {
          showToast(err.message);
        }
      });
    });
  }

  // Light tabs
  card.querySelectorAll("[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.cardTabs[d.id] = btn.dataset.tab;
      renderDeviceGrid();
    });
  });

  // Swatches
  card.querySelectorAll("[data-swatch-h]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const hue = Number(btn.dataset.swatchH);
      const saturation = Number(btn.dataset.swatchS);
      const brightness = d.light?.brightness ?? 100;
      try {
        const res = await api(`/api/devices/${encodeURIComponent(d.id)}/color`, "POST", { hue, saturation, brightness });
        upsertDeviceState(res.device);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  // Custom RGB color
  card.querySelector('[data-action="custom-color"]')?.addEventListener("input", (e) => {
    const { h, s } = hexToHsv(e.target.value);
    const brightness = d.light?.brightness ?? 100;
    debounce(`col-${d.id}`, async () => {
      try {
        const res = await api(`/api/devices/${encodeURIComponent(d.id)}/color`, "POST", {
          hue: h,
          saturation: s,
          brightness,
        });
        upsertDeviceState(res.device);
      } catch (err) {
        showToast(err.message);
      }
    }, 150);
  });

  // Color temp
  const tmpInput = card.querySelector('[data-action="temp"]');
  if (tmpInput) {
    tmpInput.addEventListener("input", (e) => {
      const kelvin = Number(e.target.value);
      const lbl = card.querySelector("[data-tmp-lbl]");
      if (lbl) lbl.textContent = `${kelvin}K`;
      debounce(`tmp-${d.id}`, async () => {
        try {
          const res = await api(`/api/devices/${encodeURIComponent(d.id)}/temp`, "POST", { kelvin });
          upsertDeviceState(res.device);
        } catch (err) {
          showToast(err.message);
        }
      });
    });
  }

  card.querySelectorAll("[data-quick-temp]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const kelvin = Number(btn.dataset.quickTemp);
      try {
        const res = await api(`/api/devices/${encodeURIComponent(d.id)}/temp`, "POST", { kelvin });
        upsertDeviceState(res.device);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  // LED Effects
  card.querySelectorAll("[data-effect]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const effect = btn.dataset.effect || null;
      try {
        const res = await api(`/api/devices/${encodeURIComponent(d.id)}/effect`, "POST", { effect });
        upsertDeviceState(res.device);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  // Child outlet switches
  card.querySelectorAll("[data-child-power]").forEach((cb) => {
    cb.addEventListener("change", async () => {
      const childId = cb.dataset.childPower;
      try {
        const res = await api(
          `/api/devices/${encodeURIComponent(d.id)}/child/${encodeURIComponent(childId)}/power`,
          "POST",
          { on: cb.checked }
        );
        upsertDeviceState(res.device);
      } catch (err) {
        showToast(err.message);
        notify();
      }
    });
  });

  // Hub Alarm
  card.querySelector("[data-alarm-toggle]")?.addEventListener("click", async (e) => {
    const active = e.currentTarget.dataset.alarmToggle === "1";
    const sound = card.querySelector("[data-alarm-sound]")?.value || null;
    try {
      const res = await api(`/api/devices/${encodeURIComponent(d.id)}/alarm`, "POST", { active, sound });
      upsertDeviceState(res.device);
    } catch (err) {
      showToast(err.message);
    }
  });

  // Generic features
  card.querySelectorAll("[data-feat-bin]").forEach((cb) => {
    cb.addEventListener("change", async () => {
      try {
        const res = await api(
          `/api/devices/${encodeURIComponent(d.id)}/feature/${encodeURIComponent(cb.dataset.featBin)}`,
          "POST",
          { value: cb.checked }
        );
        upsertDeviceState(res.device);
      } catch (err) {
        showToast(err.message);
      }
    });
  });
  card.querySelectorAll("[data-feat-num]").forEach((rng) => {
    rng.addEventListener("change", async () => {
      try {
        const res = await api(
          `/api/devices/${encodeURIComponent(d.id)}/feature/${encodeURIComponent(rng.dataset.featNum)}`,
          "POST",
          { value: Number(rng.value) }
        );
        upsertDeviceState(res.device);
      } catch (err) {
        showToast(err.message);
      }
    });
  });
  card.querySelectorAll("[data-feat-choice]").forEach((sel) => {
    sel.addEventListener("change", async () => {
      try {
        const res = await api(
          `/api/devices/${encodeURIComponent(d.id)}/feature/${encodeURIComponent(sel.dataset.featChoice)}`,
          "POST",
          { value: sel.value }
        );
        upsertDeviceState(res.device);
      } catch (err) {
        showToast(err.message);
      }
    });
  });
}

export function openAddDeviceModal() {
  openModal(
    `
    <div class="modal-head">
      <h2>Add Device Manually</h2>
      <button class="icon-btn" id="closeAddDev">&times;</button>
    </div>
    <p class="modal-desc">Use this if a Tapo/Kasa device is on a separate VLAN or did not reply to UDP broadcast discovery.</p>
    <div class="field">
      <label>Local IP Address</label>
      <input id="addDevIp" class="input" placeholder="e.g. 192.168.1.42">
    </div>
    <div class="field">
      <label>Display Name (optional)</label>
      <input id="addDevName" class="input" placeholder="Leave blank to read alias from device">
    </div>
    <div class="field">
      <label>Room</label>
      <select id="addDevRoom" class="input">
        <option value="">No Room</option>
        ${state.rooms.map((r) => `<option value="${esc(r.id)}">${esc(r.name)}</option>`).join("")}
      </select>
    </div>
    <div class="modal-footer">
      <button class="btn" id="cancelAddDev" type="button">Cancel</button>
      <button class="btn primary" id="confirmAddDev" type="button">Add & Connect</button>
    </div>
  `,
    {
      onMount: (root) => {
        root.querySelector("#closeAddDev").onclick = closeModal;
        root.querySelector("#cancelAddDev").onclick = closeModal;
        root.querySelector("#confirmAddDev").onclick = async () => {
          const ip = root.querySelector("#addDevIp").value.trim();
          const name = root.querySelector("#addDevName").value.trim();
          const room_id = root.querySelector("#addDevRoom").value || null;
          if (!ip) {
            showToast("Please enter an IP address");
            return;
          }
          const btn = root.querySelector("#confirmAddDev");
          btn.disabled = true;
          btn.textContent = "Connecting...";
          try {
            const res = await api("/api/devices", "POST", { ip, name, room_id });
            upsertDeviceState(res.device);
            closeModal();
            showToast(`Added '${res.device.name}'`);
          } catch (err) {
            showToast(err.message);
            btn.disabled = false;
            btn.textContent = "Add & Connect";
          }
        };
      },
    }
  );
}

export function openEditDeviceModal(d) {
  openModal(
    `
    <div class="modal-head">
      <h2>Edit Device</h2>
      <button class="icon-btn" id="closeEditDev">&times;</button>
    </div>
    <p class="modal-desc">${esc(d.model)}${d.mac ? ` · MAC ${esc(d.mac)}` : ""}${d.firmware ? ` · FW ${esc(d.firmware)}` : ""}</p>
    <div class="field">
      <label>Display Name</label>
      <input id="edDevName" class="input" value="${esc(d.name)}">
    </div>
    <div class="field">
      <label>Local IP Address</label>
      <input id="edDevIp" class="input" value="${esc(d.ip)}">
    </div>
    <div class="field">
      <label>Room</label>
      <select id="edDevRoom" class="input">
        <option value="">No Room</option>
        ${state.rooms
          .map((r) => `<option value="${esc(r.id)}" ${d.room_id === r.id ? "selected" : ""}>${esc(r.name)}</option>`)
          .join("")}
      </select>
    </div>
    ${
      d.status_led !== null && d.status_led !== undefined
        ? `<div class="check-row">
            <div>
              <div class="title">Hardware Status LED</div>
              <div class="sub">Toggle the indicator LED on the physical device</div>
            </div>
            <label class="switch sm">
              <input type="checkbox" id="edStatusLed" ${d.status_led ? "checked" : ""}>
              <span class="switch-track"></span>
            </label>
          </div>`
        : ""
    }
    <div class="modal-footer" style="justify-content:space-between;">
      <button class="btn danger" id="delDevBtn" type="button">Remove Device</button>
      <div style="display:flex;gap:8px;">
        <button class="btn" id="cancelEditDev" type="button">Cancel</button>
        <button class="btn primary" id="saveEditDev" type="button">Save</button>
      </div>
    </div>
  `,
    {
      onMount: (root) => {
        root.querySelector("#closeEditDev").onclick = closeModal;
        root.querySelector("#cancelEditDev").onclick = closeModal;
        root.querySelector("#edStatusLed")?.addEventListener("change", async (e) => {
          try {
            const res = await api(`/api/devices/${encodeURIComponent(d.id)}/status-led`, "POST", {
              enabled: e.target.checked,
            });
            upsertDeviceState(res.device);
            showToast("Status LED updated");
          } catch (err) {
            showToast(err.message);
          }
        });
        root.querySelector("#saveEditDev").onclick = async () => {
          const name = root.querySelector("#edDevName").value.trim();
          const ip = root.querySelector("#edDevIp").value.trim();
          const room_id = root.querySelector("#edDevRoom").value || null;
          try {
            const res = await api(`/api/devices/${encodeURIComponent(d.id)}`, "PATCH", { name, ip, room_id });
            if (res.device) upsertDeviceState(res.device);
            closeModal();
            showToast("Device updated");
          } catch (err) {
            showToast(err.message);
          }
        };
        root.querySelector("#delDevBtn").onclick = async () => {
          try {
            const res = await api(`/api/devices/${encodeURIComponent(d.id)}`, "DELETE");
            replaceAllDevices(res.devices);
            closeModal();
            showToast("Device removed");
          } catch (err) {
            showToast(err.message);
          }
        };
      },
    }
  );
}

function openSleepTimerModal(d) {
  openModal(
    `
    <div class="modal-head">
      <h2>Sleep Timer — ${esc(d.name)}</h2>
      <button class="icon-btn" id="closeTimerBtn">&times;</button>
    </div>
    <p class="modal-desc">Automatically turn this device off or on after a countdown while TapoDesk is running.</p>
    <div class="pill-row" style="margin-bottom:14px;">
      <button type="button" class="pill" data-mins="15">15 min</button>
      <button type="button" class="pill" data-mins="30">30 min</button>
      <button type="button" class="pill" data-mins="60">1 hour</button>
      <button type="button" class="pill" data-mins="120">2 hours</button>
    </div>
    <div class="field" style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
      <div>
        <label>Minutes</label>
        <input type="number" id="timerMins" class="input" min="1" max="720" value="30">
      </div>
      <div>
        <label>Action</label>
        <select id="timerAction" class="input">
          <option value="off">Turn Off</option>
          <option value="on">Turn On</option>
        </select>
      </div>
    </div>
    <div class="modal-footer" style="justify-content:space-between;">
      ${
        d.sleep_timer
          ? `<button class="btn danger" id="clearTimerBtn" type="button">Cancel Active Timer</button>`
          : `<span></span>`
      }
      <div style="display:flex;gap:8px;">
        <button class="btn" id="cancelTimerModal" type="button">Close</button>
        <button class="btn primary" id="startTimerBtn" type="button">Start Timer</button>
      </div>
    </div>
  `,
    {
      onMount: (root) => {
        root.querySelector("#closeTimerBtn").onclick = closeModal;
        root.querySelector("#cancelTimerModal").onclick = closeModal;
        root.querySelectorAll("[data-mins]").forEach((btn) => {
          btn.onclick = () => {
            root.querySelector("#timerMins").value = btn.dataset.mins;
          };
        });
        root.querySelector("#clearTimerBtn")?.addEventListener("click", async () => {
          await api(`/api/devices/${encodeURIComponent(d.id)}/sleep-timer`, "POST", { minutes: 0 });
          closeModal();
          showToast("Sleep timer cancelled");
        });
        root.querySelector("#startTimerBtn").onclick = async () => {
          const minutes = Number(root.querySelector("#timerMins").value);
          const action = root.querySelector("#timerAction").value;
          if (!minutes || minutes < 1) return;
          try {
            await api(`/api/devices/${encodeURIComponent(d.id)}/sleep-timer`, "POST", { minutes, action });
            closeModal();
            showToast(`Timer set: turn ${action} in ${minutes}m`);
          } catch (err) {
            showToast(err.message);
          }
        };
      },
    }
  );
}
