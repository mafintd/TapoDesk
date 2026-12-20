/** Quick scenes grid, Capture Current State modal, and custom scene editor. */

import { api } from "../api.js";
import { closeModal, notify, openModal, replaceAllDevices, showToast, state } from "../store.js";
import { esc, iconSvg } from "../utils.js";

const SCENE_ICONS = ["sparkles", "sun", "moon", "gamepad", "film", "zap", "flame", "bulb"];
const SCENE_ACCENTS = ["#6c8cff", "#a855f7", "#f59e0b", "#f97316", "#22c55e", "#06b6d4", "#ec4899", "#94a3b8"];

function sceneSubtitle(scene) {
  const count = (scene.actions || []).length;
  if (scene.actions?.some((a) => a.target === "all_lights")) return "All lights";
  if (scene.actions?.some((a) => a.target)) return "Smart preset";
  return `${count} device${count === 1 ? "" : "s"}`;
}

export function renderScenes() {
  const grid = document.getElementById("scenesGrid");
  if (!grid) return;

  grid.innerHTML = state.scenes
    .map(
      (s) => `
      <div class="scene-tile" data-scene="${esc(s.id)}" role="button" tabindex="0">
        <span class="scene-icon" style="background:${esc(s.accent || "#6c8cff")}26;color:${esc(s.accent || "#6c8cff")}">
          ${iconSvg(s.icon || "sparkles", 17)}
        </span>
        <span class="scene-meta">
          <span class="scene-name">${esc(s.name)}</span>
          <span class="scene-sub">${esc(sceneSubtitle(s))}</span>
        </span>
        <span class="scene-tile-actions">
          <button class="icon-btn" data-edit-scene="${esc(s.id)}" title="Edit scene" type="button">
            ${iconSvg("edit", 13)}
          </button>
          <button class="icon-btn" data-del-scene="${esc(s.id)}" title="Delete scene" type="button">
            ${iconSvg("trash", 13)}
          </button>
        </span>
      </div>
    `
    )
    .join("");

  grid.querySelectorAll(".scene-tile").forEach((tile) => {
    tile.addEventListener("click", async (e) => {
      if (e.target.closest("[data-edit-scene]") || e.target.closest("[data-del-scene]")) return;
      const sid = tile.dataset.scene;
      try {
        showToast("Applying scene...");
        const res = await api(`/api/scenes/${encodeURIComponent(sid)}/apply`, "POST");
        replaceAllDevices(res.devices);
        showToast(`Applied '${res.scene.name}'`);
      } catch (err) {
        showToast(err.message);
      }
    });
  });

  grid.querySelectorAll("[data-edit-scene]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const sc = state.scenes.find((x) => x.id === btn.dataset.editScene);
      if (sc) openEditSceneModal(sc);
    });
  });

  grid.querySelectorAll("[data-del-scene]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      const sid = btn.dataset.delScene;
      try {
        const res = await api(`/api/scenes/${encodeURIComponent(sid)}`, "DELETE");
        state.scenes = res.scenes;
        notify();
        showToast("Scene deleted");
      } catch (err) {
        showToast(err.message);
      }
    });
  });
}

export function openCaptureSceneModal() {
  const controllable = state.devices.filter((d) => d.online && d.has_power);
  let chosenIcon = "sparkles";
  let chosenAccent = "#6c8cff";

  openModal(
    `
    <div class="modal-head">
      <h2>Capture Current State</h2>
      <button class="icon-btn" id="closeCapBtn">&times;</button>
    </div>
    <p class="modal-desc">Save the live power, brightness, color, temperature, or LED effect of your selected devices as a one-click scene.</p>
    <div class="field">
      <label>Scene Name</label>
      <input id="capName" class="input" placeholder="e.g. Late Night Coding">
    </div>
    <div class="field">
      <label>Icon & Accent Color</label>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;">
        ${SCENE_ICONS.map(
          (ic) => `<button type="button" class="icon-btn ${ic === chosenIcon ? "active" : ""}" data-cap-icon="${ic}">${iconSvg(ic, 16)}</button>`
        ).join("")}
      </div>
      <div class="swatches">
        ${SCENE_ACCENTS.map(
          (col) => `<button type="button" class="swatch" data-cap-accent="${col}" style="background:${col};${col === chosenAccent ? "border-color:#fff;transform:scale(1.14)" : ""}"></button>`
        ).join("")}
      </div>
    </div>
    <div class="field">
      <label>Devices to Include (${controllable.length} online)</label>
      <div style="max-height:180px;overflow-y:auto;display:flex;flex-direction:column;gap:6px;">
        ${
          controllable.length === 0
            ? `<p style="font-size:12px;color:var(--muted);">No online controllable devices found.</p>`
            : controllable
                .map(
                  (d) => `
              <label class="sub-row" style="cursor:pointer;">
                <span>
                  <span class="sub-row-title">${esc(d.name)}</span>
                  <span class="sub-row-meta" style="margin-left:6px;">${d.is_on ? "On" : "Off"}${d.light ? ` · ${d.light.brightness}%` : ""}</span>
                </span>
                <input type="checkbox" class="cap-dev-cb" value="${esc(d.id)}" checked>
              </label>
            `
                )
                .join("")
        }
      </div>
    </div>
    <div class="modal-footer">
      <button class="btn" id="cancelCapBtn" type="button">Cancel</button>
      <button class="btn primary" id="saveCapBtn" type="button">Save Scene</button>
    </div>
  `,
    {
      onMount: (root) => {
        root.querySelector("#closeCapBtn").onclick = closeModal;
        root.querySelector("#cancelCapBtn").onclick = closeModal;
        root.querySelectorAll("[data-cap-icon]").forEach((btn) => {
          btn.onclick = () => {
            chosenIcon = btn.dataset.capIcon;
            root.querySelectorAll("[data-cap-icon]").forEach((b) => b.classList.toggle("active", b === btn));
          };
        });
        root.querySelectorAll("[data-cap-accent]").forEach((btn) => {
          btn.onclick = () => {
            chosenAccent = btn.dataset.capAccent;
            root.querySelectorAll("[data-cap-accent]").forEach((b) => {
              b.style.borderColor = b === btn ? "#fff" : "rgba(255,255,255,0.18)";
              b.style.transform = b === btn ? "scale(1.14)" : "";
            });
          };
        });
        root.querySelector("#saveCapBtn").onclick = async () => {
          const name = root.querySelector("#capName").value.trim();
          if (!name) {
            showToast("Please enter a scene name");
            return;
          }
          const device_ids = Array.from(root.querySelectorAll(".cap-dev-cb:checked")).map((cb) => cb.value);
          try {
            const res = await api("/api/scenes/capture", "POST", {
              name,
              icon: chosenIcon,
              accent: chosenAccent,
              device_ids,
            });
            state.scenes = res.scenes;
            notify();
            closeModal();
            showToast(`Scene '${res.scene.name}' saved`);
          } catch (err) {
            showToast(err.message);
          }
        };
      },
    }
  );
}

function openEditSceneModal(scene) {
  let chosenIcon = scene.icon || "sparkles";
  let chosenAccent = scene.accent || "#6c8cff";
  openModal(
    `
    <div class="modal-head">
      <h2>Edit Scene</h2>
      <button class="icon-btn" id="closeEdSc">&times;</button>
    </div>
    <div class="field">
      <label>Scene Name</label>
      <input id="edScName" class="input" value="${esc(scene.name)}">
    </div>
    <div class="field">
      <label>Icon & Accent</label>
      <div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px;">
        ${SCENE_ICONS.map(
          (ic) => `<button type="button" class="icon-btn ${ic === chosenIcon ? "active" : ""}" data-ed-icon="${ic}">${iconSvg(ic, 16)}</button>`
        ).join("")}
      </div>
      <div class="swatches">
        ${SCENE_ACCENTS.map(
          (col) => `<button type="button" class="swatch" data-ed-accent="${col}" style="background:${col};${col === chosenAccent ? "border-color:#fff;transform:scale(1.14)" : ""}"></button>`
        ).join("")}
      </div>
    </div>
    <div class="modal-footer">
      <button class="btn" id="cancelEdSc" type="button">Cancel</button>
      <button class="btn primary" id="saveEdSc" type="button">Save Changes</button>
    </div>
  `,
    {
      onMount: (root) => {
        root.querySelector("#closeEdSc").onclick = closeModal;
        root.querySelector("#cancelEdSc").onclick = closeModal;
        root.querySelectorAll("[data-ed-icon]").forEach((btn) => {
          btn.onclick = () => {
            chosenIcon = btn.dataset.edIcon;
            root.querySelectorAll("[data-ed-icon]").forEach((b) => b.classList.toggle("active", b === btn));
          };
        });
        root.querySelectorAll("[data-ed-accent]").forEach((btn) => {
          btn.onclick = () => {
            chosenAccent = btn.dataset.edAccent;
            root.querySelectorAll("[data-ed-accent]").forEach((b) => {
              b.style.borderColor = b === btn ? "#fff" : "rgba(255,255,255,0.18)";
              b.style.transform = b === btn ? "scale(1.14)" : "";
            });
          };
        });
        root.querySelector("#saveEdSc").onclick = async () => {
          const name = root.querySelector("#edScName").value.trim();
          if (!name) return;
          try {
            const res = await api(`/api/scenes/${encodeURIComponent(scene.id)}`, "PATCH", {
              ...scene,
              name,
              icon: chosenIcon,
              accent: chosenAccent,
            });
            state.scenes = res.scenes;
            notify();
            closeModal();
            showToast("Scene updated");
          } catch (err) {
            showToast(err.message);
          }
        };
      },
    }
  );
}
