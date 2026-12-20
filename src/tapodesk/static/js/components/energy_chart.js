/** Zero-dependency SVG energy consumption chart modal (24h Watts, 7d & 30d kWh). */

import { api } from "../api.js";
import { closeModal, openModal, showToast } from "../store.js";
import { esc } from "../utils.js";

function renderSvgChart(data) {
  const points = data.points || [];
  if (points.length === 0) {
    return `<div style="padding:42px 0;text-align:center;color:var(--muted);font-size:13px;">
      No energy samples recorded yet for this range. Keep TapoDesk running to build history.
    </div>`;
  }

  const w = 600;
  const h = 210;
  const padL = 44;
  const padR = 14;
  const padT = 16;
  const padB = 30;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const maxVal = Math.max(...points.map((p) => p.value), 0.1) * 1.12;
  const isBar = data.range !== "24h";

  const yTicks = [0, 0.5, 1].map((f) => {
    const val = maxVal * f;
    const y = padT + plotH - plotH * f;
    const label = data.unit === "W" ? `${Math.round(val)}W` : `${val.toFixed(1)}`;
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="rgba(255,255,255,0.07)" stroke-dasharray="3 4"/>
      <text x="${padL - 8}" y="${(y + 4).toFixed(1)}" fill="#8491ad" font-size="10.5" text-anchor="end">${label}</text>
    `;
  }).join("");

  const labelStep = Math.max(1, Math.ceil(points.length / 7));
  let seriesSvg = "";
  let xLabels = "";

  if (isBar) {
    const step = plotW / points.length;
    const barW = Math.max(4, Math.min(26, step * 0.65));
    seriesSvg = points
      .map((p, idx) => {
        const x = padL + idx * step + (step - barW) / 2;
        const barH = (p.value / maxVal) * plotH;
        const y = padT + plotH - barH;
        if (idx % labelStep === 0 || idx === points.length - 1) {
          xLabels += `<text x="${(x + barW / 2).toFixed(1)}" y="${h - 8}" fill="#8491ad" font-size="10" text-anchor="middle">${esc(p.label)}</text>`;
        }
        return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${Math.max(2, barH).toFixed(1)}" rx="4" fill="url(#energyGrad)">
          <title>${esc(p.day || p.label)}: ${p.value} ${esc(data.unit)}${p.peak_w ? ` (Peak ${p.peak_w}W)` : ""}</title>
        </rect>`;
      })
      .join("");
  } else {
    const coords = points.map((p, idx) => {
      const x = padL + (points.length === 1 ? plotW / 2 : (idx / (points.length - 1)) * plotW);
      const y = padT + plotH - (p.value / maxVal) * plotH;
      if (idx % labelStep === 0 || idx === points.length - 1) {
        xLabels += `<text x="${x.toFixed(1)}" y="${h - 8}" fill="#8491ad" font-size="10" text-anchor="middle">${esc(p.label)}</text>`;
      }
      return { x, y, p };
    });
    const linePath = coords.map((c, i) => `${i === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
    const areaPath = `${linePath} L${coords[coords.length - 1].x.toFixed(1)},${(padT + plotH).toFixed(1)} L${coords[0].x.toFixed(1)},${(padT + plotH).toFixed(1)} Z`;
    const dots = coords
      .map(
        (c) => `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="2.8" fill="#6c8cff">
          <title>${esc(c.p.label)}: ${c.p.value} W</title>
        </circle>`
      )
      .join("");
    seriesSvg = `
      <path d="${areaPath}" fill="url(#energyArea)"/>
      <path d="${linePath}" fill="none" stroke="#6c8cff" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"/>
      ${dots}
    `;
  }

  return `
    <svg viewBox="0 0 ${w} ${h}" width="100%" style="display:block;overflow:visible;">
      <defs>
        <linearGradient id="energyGrad" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#6c8cff"/>
          <stop offset="100%" stop-color="#8b5cf6" stop-opacity="0.72"/>
        </linearGradient>
        <linearGradient id="energyArea" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#6c8cff" stop-opacity="0.34"/>
          <stop offset="100%" stop-color="#6c8cff" stop-opacity="0.02"/>
        </linearGradient>
      </defs>
      ${yTicks}
      ${seriesSvg}
      ${xLabels}
    </svg>
  `;
}

export function openEnergyModal(device) {
  let activeRange = "24h";

  const loadRange = async (root, rangeKey) => {
    activeRange = rangeKey;
    root.querySelectorAll("[data-erange]").forEach((b) => b.classList.toggle("active", b.dataset.erange === rangeKey));
    const chartBox = root.querySelector("#energyChartBox");
    const kpiBox = root.querySelector("#energyKpis");
    chartBox.innerHTML = `<p style="padding:36px 0;text-align:center;color:var(--muted);">Loading history...</p>`;

    try {
      const data = await api(`/api/devices/${encodeURIComponent(device.id)}/energy?range=${rangeKey}`);
      chartBox.innerHTML = renderSvgChart(data);
      const s = data.summary || {};
      const rate = data.rate_kwh || 0.15;
      const cur = data.currency || "USD";

      if (rangeKey === "24h") {
        const estMonth = ((s.month_kwh || 0) * rate).toFixed(2);
        kpiBox.innerHTML = `
          <div class="kpi-box"><div class="val">${s.current_w ?? 0} W</div><div class="lbl">Current Load</div></div>
          <div class="kpi-box"><div class="val">${s.peak_w ?? 0} W</div><div class="lbl">24h Peak</div></div>
          <div class="kpi-box"><div class="val">${s.today_kwh ?? 0} kWh</div><div class="lbl">Today</div></div>
          <div class="kpi-box"><div class="val">${s.month_kwh ?? 0} kWh</div><div class="lbl">This Month (~${estMonth} ${esc(cur)})</div></div>
        `;
      } else {
        const estCost = ((s.total_kwh || 0) * rate).toFixed(2);
        kpiBox.innerHTML = `
          <div class="kpi-box"><div class="val">${s.total_kwh ?? 0} kWh</div><div class="lbl">${rangeKey.toUpperCase()} Total</div></div>
          <div class="kpi-box"><div class="val">${s.avg_daily_kwh ?? 0} kWh</div><div class="lbl">Daily Average</div></div>
          <div class="kpi-box"><div class="val">${s.peak_w ?? 0} W</div><div class="lbl">Peak Load</div></div>
          <div class="kpi-box"><div class="val">${estCost} ${esc(cur)}</div><div class="lbl">Est. Cost (@ ${rate}/kWh)</div></div>
        `;
      }
    } catch (err) {
      showToast(err.message);
    }
  };

  openModal(
    `
    <div class="modal-head">
      <h2>Energy Monitor — ${esc(device.name)}</h2>
      <button class="icon-btn" id="closeEnBtn">&times;</button>
    </div>
    <p class="modal-desc">${esc(device.model)} · Local SQLite power telemetry (live wattage & daily kWh rollups)</p>
    <div class="seg-tabs" style="max-width:360px;">
      <button type="button" class="seg-tab active" data-erange="24h" style="white-space:nowrap;">24 Hours (W)</button>
      <button type="button" class="seg-tab" data-erange="7d" style="white-space:nowrap;">7 Days (kWh)</button>
      <button type="button" class="seg-tab" data-erange="30d" style="white-space:nowrap;">30 Days (kWh)</button>
    </div>
    <div id="energyChartBox" class="chart-wrap"></div>
    <div id="energyKpis" class="chart-kpis"></div>
    <div class="modal-footer">
      <button class="btn" id="doneEnBtn" type="button">Close</button>
    </div>
  `,
    {
      wide: true,
      onMount: (root) => {
        root.querySelector("#closeEnBtn").onclick = closeModal;
        root.querySelector("#doneEnBtn").onclick = closeModal;
        root.querySelectorAll("[data-erange]").forEach((btn) => {
          btn.onclick = () => loadRange(root, btn.dataset.erange);
        });
        loadRange(root, activeRange);
      },
    }
  );
}
