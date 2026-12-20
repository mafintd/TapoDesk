/** Room filter tabs, bulk room power actions, and room management modal. */

import { api } from "../api.js";
import { closeModal, notify, openModal, replaceAllDevices, showToast, state } from "../store.js";
import { esc } from "../utils.js";

export function renderRoomsBar() {
  const tabsEl = document.getElementById("roomsTabs");
  const powerBox = document.getElementById("roomPowerControls");
  if (!tabsEl) return;

  const counts = { all: state.devices.length };
  for (const d of state.devices) {
    if (d.room_id) counts[d.room_id] = (counts[d.room_id] || 0) + 1;
  }

  const tabs = [
    { id: "all", name: "All Devices", count: counts.all },
    ...state.rooms.map((r) => ({ id: r.id, name: r.name, count: counts[r.id] || 0 })),
  ];

  // Reset active room if it was deleted
  if (state.activeRoomId !== "all" && !state.rooms.some((r) => r.id === state.activeRoomId)) {
    state.activeRoomId = "all";
  }

  tabsEl.innerHTML = tabs
    .map(
      (t) => `
      <button type="button" class="room-tab ${state.activeRoomId === t.id ? "active" : ""}" data-room="${esc(t.id)}">
        <span>${esc(t.name)}</span>
        <span class="room-count">${t.count}</span>
      </button>
    `
    )
    .join("");

  tabsEl.querySelectorAll(".room-tab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeRoomId = btn.dataset.room;
      notify();
    });
  });

  if (state.activeRoomId !== "all") {
    powerBox.classList.remove("hidden");
  } else {
    powerBox.classList.add("hidden");
  }
}

export async function toggleActiveRoomPower(on) {
  if (state.activeRoomId === "all") return;
  try {
    const res = await api(`/api/rooms/${encodeURIComponent(state.activeRoomId)}/power`, "POST", { on });
    replaceAllDevices(res.devices);
    showToast(`Turned room devices ${on ? "on" : "off"}`);
  } catch (err) {
    showToast(err.message);
  }
}

export function openRoomsModal() {
  const renderModal = () => {
    openModal(
      `
      <div class="modal-head">
        <h2>Manage Rooms</h2>
        <button class="icon-btn" id="closeRoomsBtn" title="Close">&times;</button>
      </div>
      <p class="modal-desc">Group devices by room to filter your dashboard and toggle entire rooms at once.</p>
      <div class="field" style="display:flex;gap:8px;align-items:flex-end;">
        <div style="flex:1;">
          <label>New Room Name</label>
          <input id="newRoomName" class="input" placeholder="e.g. Living Room, Office, Bedroom">
        </div>
        <button class="btn primary" id="createRoomBtn" type="button">Add Room</button>
      </div>
      <div id="roomsListWrap" style="margin-top:14px;">
        ${
          state.rooms.length === 0
            ? `<p style="font-size:12.5px;color:var(--muted);">No rooms created yet.</p>`
            : state.rooms
                .map(
                  (r) => `
              <div class="list-row">
                <div>
                  <div class="sub-row-title">${esc(r.name)}</div>
                  <div class="sub-row-meta">${state.devices.filter((d) => d.room_id === r.id).length} device(s)</div>
                </div>
                <button class="btn sm danger" data-del-room="${esc(r.id)}" type="button">Delete</button>
              </div>
            `
                )
                .join("")
        }
      </div>
      <div class="modal-footer">
        <button class="btn" id="doneRoomsBtn" type="button">Done</button>
      </div>
    `,
      {
        onMount: (root) => {
          root.querySelector("#closeRoomsBtn").onclick = closeModal;
          root.querySelector("#doneRoomsBtn").onclick = closeModal;
          const create = async () => {
            const name = root.querySelector("#newRoomName").value.trim();
            if (!name) return;
            try {
              const res = await api("/api/rooms", "POST", { name });
              state.rooms = res.rooms;
              notify();
              renderModal();
              showToast(`Room '${name}' created`);
            } catch (err) {
              showToast(err.message);
            }
          };
          root.querySelector("#createRoomBtn").onclick = create;
          root.querySelector("#newRoomName").addEventListener("keydown", (e) => {
            if (e.key === "Enter") create();
          });
          root.querySelectorAll("[data-del-room]").forEach((btn) => {
            btn.onclick = async () => {
              const rid = btn.dataset.delRoom;
              try {
                const res = await api(`/api/rooms/${encodeURIComponent(rid)}`, "DELETE");
                state.rooms = res.rooms;
                state.devices.forEach((d) => {
                  if (d.room_id === rid) d.room_id = null;
                });
                notify();
                renderModal();
                showToast("Room deleted");
              } catch (err) {
                showToast(err.message);
              }
            };
          });
        },
      }
    );
  };
  renderModal();
}
