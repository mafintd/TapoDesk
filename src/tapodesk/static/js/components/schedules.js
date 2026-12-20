/** Schedules & automation management view. */

import { api } from "../api.js";
import { closeModal, notify, openModal, showToast, state } from "../store.js";
import { DAY_NAMES, esc, iconSvg } from "../utils.js";

function targetLabel(sched) {
  if (sched.target_type === "scene") {
    const sc = state.scenes.find((s) => s.id === sched.target_id);
    return `Scene: ${sc ? sc.name : sched.target_id}`;
  }
  const dev = state.devices.find((d) => d.id === sched.target_id);
  const power = sched.action?.power ? "Turn On" : "Turn Off";
  return `${power}: ${dev ? dev.name : sched.target_id}`;
}

export function renderSchedulesView() {
  const container = document.getElementById("view-schedules");
  if (!container || state.activeView !== "schedules") return;

  const startupScene = state.preferences.startup_scene_id || "";

  container.innerHTML = `
    <div class="panel-grid">
      <div class="panel-card" style="grid-column:1/-1;">
        <div class="section-bar" style="margin-bottom:14px;">
          <div>
            <h2>Recurring Schedules</h2>
            <p class="panel-desc" style="margin-bottom:0;">Run scenes or toggle devices automatically at specific times while TapoDesk runs in the tray.</p>
          </div>
          <button type="button" class="btn primary" id="btnNewSchedule">+ New Schedule</button>
        </div>

        <div id="schedulesList">
          ${
            state.schedules.length === 0
              ? `<div class="empty-state" style="padding:28px;">
                  <h3>No schedules configured</h3>
                  <p style="margin-bottom:0;">Create a schedule to automate morning focus lighting, evening dimming, or turning plugs off overnight.</p>
                </div>`
              : state.schedules
                  .map(
                    (s) => `
                <div class="list-row">
                  <div>
                    <div class="sub-row-title">${esc(s.name)} · <span style="color:var(--accent)">${esc(s.time)}</span></div>
                    <div class="sub-row-meta">${esc(targetLabel(s))}${s.last_run ? ` · Last run: ${esc(s.last_run.replace("T", " "))}` : ""}</div>
                    <div class="day-chips">
                      ${DAY_NAMES.map(
                        (dName, idx) => `<span class="day-chip ${(s.days || []).includes(idx) ? "active" : ""}">${dName}</span>`
                      ).join("")}
                    </div>
                  </div>
                  <div style="display:flex;align-items:center;gap:8px;">
                    <button type="button" class="icon-btn" data-edit-sched="${esc(s.id)}" title="Edit">${iconSvg("edit", 14)}</button>
                    <button type="button" class="icon-btn" data-del-sched="${esc(s.id)}" title="Delete">${iconSvg("trash", 14)}</button>
                    <label class="switch sm">
                      <input type="checkbox" data-toggle-sched="${esc(s.id)}" ${s.enabled ? "checked" : ""}>
                      <span class="switch-track"></span>
                    </label>
                  </div>
                </div>
              `
                  )
                  .join("")
          }
        </div>
      </div>

      <div class="panel-card">
        <h2>Startup Action</h2>
        <p class="panel-desc">Optionally trigger a scene automatically whenever TapoDesk starts (e.g. when your PC boots).</p>
        <div class="field">
          <label>Scene on App Launch</label>
          <select id="startupSceneSelect" class="input">
            <option value="">None (Do nothing on launch)</option>
            ${state.scenes
              .map(
                (s) => `<option value="${esc(s.id)}" ${startupScene === s.id ? "selected" : ""}>${esc(s.name)}</option>`
              )
              .join("")}
          </select>
        </div>
      </div>
    </div>
  `;

  container.querySelector("#btnNewSchedule").onclick = () => openScheduleModal(null);
  container.querySelector("#startupSceneSelect").onchange = async (e) => {
    const val = e.target.value || null;
    try {
      const res = await api("/api/settings", "PUT", { startup_scene_id: val });
      state.preferences = res.preferences;
      showToast("Startup action updated");
    } catch (err) {
      showToast(err.message);
    }
  };

  container.querySelectorAll("[data-edit-sched]").forEach((btn) => {
    btn.onclick = () => {
      const s = state.schedules.find((x) => x.id === btn.dataset.editSched);
      if (s) openScheduleModal(s);
    };
  });

  container.querySelectorAll("[data-del-sched]").forEach((btn) => {
    btn.onclick = async () => {
      try {
        const res = await api(`/api/schedules/${encodeURIComponent(btn.dataset.delSched)}`, "DELETE");
        state.schedules = res.schedules;
        notify();
        showToast("Schedule deleted");
      } catch (err) {
        showToast(err.message);
      }
    };
  });

  container.querySelectorAll("[data-toggle-sched]").forEach((cb) => {
    cb.onchange = async () => {
      const s = state.schedules.find((x) => x.id === cb.dataset.toggleSched);
      if (!s) return;
      try {
        const res = await api(`/api/schedules/${encodeURIComponent(s.id)}`, "PATCH", { ...s, enabled: cb.checked });
        state.schedules = res.schedules;
        notify();
      } catch (err) {
        showToast(err.message);
      }
    };
  });
}

function openScheduleModal(existing) {
  const days = new Set(existing?.days || [0, 1, 2, 3, 4]);
  let targetType = existing?.target_type || "scene";

  openModal(
    `
    <div class="modal-head">
      <h2>${existing ? "Edit Schedule" : "New Schedule"}</h2>
      <button class="icon-btn" id="closeSchedModal">&times;</button>
    </div>
    <div class="field">
      <label>Schedule Name</label>
      <input id="schedName" class="input" placeholder="e.g. Morning Focus" value="${esc(existing?.name || "")}">
    </div>
    <div class="field" style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
      <div>
        <label>Time (Local)</label>
        <input id="schedTime" type="time" class="input" value="${esc(existing?.time || "08:30")}">
      </div>
      <div>
        <label>Target Type</label>
        <select id="schedType" class="input">
          <option value="scene" ${targetType === "scene" ? "selected" : ""}>Apply Scene</option>
          <option value="device" ${targetType === "device" ? "selected" : ""}>Toggle Device</option>
        </select>
      </div>
    </div>
    <div class="field" id="schedTargetBox"></div>
    <div class="field">
      <label>Days of Week</label>
      <div class="day-chips" id="schedDaysPick">
        ${DAY_NAMES.map(
          (d, i) => `<button type="button" class="day-chip ${days.has(i) ? "active" : ""}" data-day="${i}">${d}</button>`
        ).join("")}
      </div>
    </div>
    <div class="modal-footer">
      <button class="btn" id="cancelSchedModal" type="button">Cancel</button>
      <button class="btn primary" id="saveSchedBtn" type="button">Save Schedule</button>
    </div>
  `,
    {
      onMount: (root) => {
        root.querySelector("#closeSchedModal").onclick = closeModal;
        root.querySelector("#cancelSchedModal").onclick = closeModal;

        const renderTargetPicker = () => {
          const box = root.querySelector("#schedTargetBox");
          if (targetType === "scene") {
            box.innerHTML = `
              <label>Scene</label>
              <select id="schedTargetId" class="input">
                ${state.scenes
                  .map(
                    (s) =>
                      `<option value="${esc(s.id)}" ${existing?.target_id === s.id ? "selected" : ""}>${esc(s.name)}</option>`
                  )
                  .join("")}
              </select>
            `;
          } else {
            const curPow = existing?.action?.power ? "1" : "0";
            box.innerHTML = `
              <div style="display:grid;grid-template-columns:2fr 1fr;gap:8px;">
                <div>
                  <label>Device</label>
                  <select id="schedTargetId" class="input">
                    ${state.devices
                      .filter((d) => d.has_power)
                      .map(
                        (d) =>
                          `<option value="${esc(d.id)}" ${existing?.target_id === d.id ? "selected" : ""}>${esc(d.name)}</option>`
                      )
                      .join("")}
                  </select>
                </div>
                <div>
                  <label>Power</label>
                  <select id="schedDevPow" class="input">
                    <option value="1" ${curPow === "1" ? "selected" : ""}>Turn On</option>
                    <option value="0" ${curPow === "0" ? "selected" : ""}>Turn Off</option>
                  </select>
                </div>
              </div>
            `;
          }
        };

        renderTargetPicker();
        root.querySelector("#schedType").onchange = (e) => {
          targetType = e.target.value;
          renderTargetPicker();
        };

        root.querySelectorAll("#schedDaysPick [data-day]").forEach((btn) => {
          btn.onclick = () => {
            const idx = Number(btn.dataset.day);
            if (days.has(idx)) days.delete(idx);
            else days.add(idx);
            btn.classList.toggle("active", days.has(idx));
          };
        });

        root.querySelector("#saveSchedBtn").onclick = async () => {
          const name = root.querySelector("#schedName").value.trim() || "Schedule";
          const timeVal = root.querySelector("#schedTime").value || "08:30";
          const target_id = root.querySelector("#schedTargetId")?.value || "";
          if (!target_id) {
            showToast("Please select a target");
            return;
          }
          const payload = {
            name,
            enabled: existing ? existing.enabled : true,
            days: Array.from(days).sort(),
            time: timeVal,
            target_type: targetType,
            target_id,
            action: targetType === "device" ? { power: root.querySelector("#schedDevPow").value === "1" } : null,
          };
          try {
            const url = existing ? `/api/schedules/${encodeURIComponent(existing.id)}` : "/api/schedules";
            const res = await api(url, existing ? "PATCH" : "POST", payload);
            state.schedules = res.schedules;
            notify();
            closeModal();
            showToast("Schedule saved");
          } catch (err) {
            showToast(err.message);
          }
        };
      },
    }
  );
}
