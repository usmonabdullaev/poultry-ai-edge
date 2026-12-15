const DEVICE_ICONS = {
  feeder: "bi-basket2-fill",
  water: "bi-droplet-fill",
  medicine: "bi-capsule",
  lighting: "bi-lightbulb-fill",
};

let hardwareStates = [];
let medicineModalInstance = null;

function initHardwareUI() {
  const modalEl = document.getElementById("medicineConfirmModal");
  medicineModalInstance = new bootstrap.Modal(modalEl);

  document.getElementById("confirmMedicineBtn").addEventListener("click", async () => {
    medicineModalInstance.hide();
    await sendHardwareCommand("medicine", "ON", 5);
  });
}

async function loadHardwareStates() {
  try {
    const res = await fetch("/api/hardware/state");
    if (!res.ok) return;
    hardwareStates = await res.json();
    renderHardwareCards();
  } catch (err) {
    console.error("Failed to load hardware states:", err);
  }
}

function updateHardwareState(updated) {
  const idx = hardwareStates.findIndex((s) => s.device === updated.device);
  if (idx >= 0) {
    hardwareStates[idx] = updated;
  } else {
    hardwareStates.push(updated);
  }
  renderHardwareCards();
}

async function sendHardwareCommand(device, action, durationSec = null) {
  try {
    const body = { action };
    if (durationSec !== null) {
      body.duration_sec = durationSec;
    }
    const res = await fetch(`/api/hardware/${device}/control`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      showToast("Ошибка управления устройством", "danger");
      return;
    }
    const data = await res.json();
    updateHardwareState(data);
  } catch (err) {
    console.error("Control error:", err);
    showToast("Нет связи с сервером", "danger");
  }
}

function handleDeviceToggle(device, turnOn) {
  if (device === "medicine" && turnOn) {
    medicineModalInstance.show();
    return;
  }
  sendHardwareCommand(device, turnOn ? "ON" : "OFF");
}

function renderHardwareCards() {
  const container = document.getElementById("hardwareCardsContainer");
  if (!container) return;

  container.innerHTML = hardwareStates
    .map((item) => {
      const icon = DEVICE_ICONS[item.device] || "bi-gear-fill";
      const badgeClass = item.is_on ? "bg-success" : "bg-secondary";
      const badgeText = item.is_on ? "ВКЛ" : "ВЫКЛ";
      const cardBorder = item.is_on ? "edge-card-active" : "";

      return `
        <div class="col-sm-6 col-xl-3">
          <div class="card edge-card ${cardBorder} p-3 h-100 d-flex flex-column justify-content-between">
            <div>
              <div class="d-flex justify-content-between align-items-start mb-2">
                <div class="d-flex align-items-center gap-2">
                  <i class="bi ${icon} fs-4 ${item.is_on ? "text-success" : "text-info"}"></i>
                  <div>
                    <div class="fw-semibold">${item.label}</div>
                    <div class="small text-secondary">Coil ${item.coil} (${item.device})</div>
                  </div>
                </div>
                <span class="badge ${badgeClass}">${badgeText}</span>
              </div>
            </div>
            <div class="d-flex gap-2 mt-3">
              <button
                class="btn btn-sm ${item.is_on ? "btn-outline-success" : "btn-success"} flex-fill"
                onclick="handleDeviceToggle('${item.device}', true)"
                ${item.is_on ? "disabled" : ""}
              >
                <i class="bi bi-power me-1"></i>Включить
              </button>
              <button
                class="btn btn-sm ${!item.is_on ? "btn-outline-secondary" : "btn-danger"} flex-fill"
                onclick="handleDeviceToggle('${item.device}', false)"
                ${!item.is_on ? "disabled" : ""}
              >
                Выключить
              </button>
            </div>
          </div>
        </div>
      `;
    })
    .join("");
}
