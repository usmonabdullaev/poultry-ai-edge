let telemetryChart = null;
let ws = null;

function showToast(message, variant = "info") {
  const container = document.getElementById("toastContainer");
  const toastEl = document.createElement("div");
  toastEl.className = `toast align-items-center text-bg-${variant} border-0`;
  toastEl.setAttribute("role", "alert");
  toastEl.innerHTML = `
    <div class="d-flex">
      <div class="toast-body">${message}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
    </div>
  `;
  container.appendChild(toastEl);
  const toast = new bootstrap.Toast(toastEl, { delay: 4000 });
  toast.show();
  toastEl.addEventListener("hidden.bs.toast", () => toastEl.remove());
}

function initTelemetryChart() {
  const ctx = document.getElementById("telemetryChart").getContext("2d");
  telemetryChart = new Chart(ctx, {
    type: "line",
    data: {
      labels: [],
      datasets: [
        {
          label: "Температура (°C)",
          data: [],
          borderColor: "#f59e0b",
          backgroundColor: "rgba(245, 158, 11, 0.15)",
          tension: 0.3,
          yAxisID: "yTemp",
        },
        {
          label: "Влажность (%)",
          data: [],
          borderColor: "#38bdf8",
          backgroundColor: "rgba(56, 189, 248, 0.15)",
          tension: 0.3,
          yAxisID: "yHum",
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {
        legend: { labels: { color: "#cbd5e1" } },
      },
      scales: {
        x: {
          ticks: { color: "#94a3b8", maxTicksLimit: 8 },
          grid: { color: "rgba(148, 163, 184, 0.1)" },
        },
        yTemp: {
          type: "linear",
          position: "left",
          min: 15,
          max: 35,
          ticks: { color: "#f59e0b" },
          grid: { color: "rgba(148, 163, 184, 0.1)" },
        },
        yHum: {
          type: "linear",
          position: "right",
          min: 30,
          max: 90,
          ticks: { color: "#38bdf8" },
          grid: { drawOnChartArea: false },
        },
      },
    },
  });
}

function pushTelemetryPoint(point) {
  if (!telemetryChart) return;
  const label = new Date(point.recorded_at).toLocaleTimeString("ru-RU", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });

  telemetryChart.data.labels.push(label);
  telemetryChart.data.datasets[0].data.push(point.temp);
  telemetryChart.data.datasets[1].data.push(point.humidity);

  if (telemetryChart.data.labels.length > 30) {
    telemetryChart.data.labels.shift();
    telemetryChart.data.datasets[0].data.shift();
    telemetryChart.data.datasets[1].data.shift();
  }
  telemetryChart.update();

  document.getElementById("telemetryLastValues").textContent =
    `${point.temp}°C · ${point.humidity}%`;
  document.getElementById("connWaterFlow").textContent = `${point.water_flow} л/мин`;
}

async function loadRecentTelemetry() {
  try {
    const res = await fetch("/api/telemetry/recent?limit=25");
    if (!res.ok) return;
    const rows = await res.json();
    rows.forEach(pushTelemetryPoint);
  } catch (err) {
    console.error("Failed to load telemetry:", err);
  }
}

function setWsStatus(online, plcStatus = null) {
  const badge = document.getElementById("wsStatusBadge");
  const connWs = document.getElementById("connWsText");
  if (online) {
    badge.innerHTML = `<span class="status-dot online"></span><span>WebSocket: Online</span>`;
    connWs.textContent = "Online";
    connWs.className = "fw-semibold text-success";
  } else {
    badge.innerHTML = `<span class="status-dot offline"></span><span>WebSocket: Offline</span>`;
    connWs.textContent = "Offline";
    connWs.className = "fw-semibold text-danger";
  }

  if (plcStatus) {
    document.getElementById("plcStatusBadge").textContent = `ПЛК: ${plcStatus}`;
    document.getElementById("connPlcText").textContent = plcStatus;
  }
}

function connectWebSocket() {
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${proto}//${window.location.host}/ws`;
  ws = new WebSocket(wsUrl);

  ws.onopen = () => {
    setWsStatus(true);
  };

  ws.onmessage = (event) => {
    try {
      const msg = JSON.parse(event.data);
      if (msg.type === "init") {
        hardwareStates = msg.hardware || [];
        renderHardwareCards();
        setWsStatus(true, msg.plc_status);
      } else if (msg.type === "hardware_state") {
        updateHardwareState(msg.data);
        if (msg.plc_status) setWsStatus(true, msg.plc_status);
      } else if (msg.type === "telemetry") {
        pushTelemetryPoint(msg.data);
      } else if (msg.type === "incident_alert") {
        handleIncomingIncident(msg.data);
      } else if (msg.type === "incident_updated") {
        handleUpdatedIncident(msg.data);
      }
    } catch (err) {
      console.error("WS parse error:", err);
    }
  };

  ws.onclose = () => {
    setWsStatus(false);
    setTimeout(connectWebSocket, 3000);
  };

  ws.onerror = () => {
    ws.close();
  };
}

document.addEventListener("DOMContentLoaded", async () => {
  initHardwareUI();
  initIncidentsUI();
  initSchedulesUI();
  initTelemetryChart();

  await Promise.all([
    loadHardwareStates(),
    loadIncidents(),
    loadSchedules(),
    loadRecentTelemetry(),
  ]);

  connectWebSocket();
});
