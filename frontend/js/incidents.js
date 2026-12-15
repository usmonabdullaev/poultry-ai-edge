let incidentsList = [];
let liveAlertModalInstance = null;
let currentModalIncidentId = null;

function initIncidentsUI() {
  const modalEl = document.getElementById("liveAlertModal");
  liveAlertModalInstance = new bootstrap.Modal(modalEl);

  document.getElementById("simulateAlertBtn").addEventListener("click", async () => {
    const btn = document.getElementById("simulateAlertBtn");
    btn.disabled = true;
    try {
      const res = await fetch("/api/incidents/simulate", { method: "POST" });
      if (res.ok) {
        showToast("Симуляция тревоги ИИ отправлена", "warning");
      } else {
        showToast("Ошибка симуляции тревоги", "danger");
      }
    } catch (err) {
      showToast("Нет связи с сервером", "danger");
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById("liveAlertApproveBtn").addEventListener("click", async () => {
    if (currentModalIncidentId !== null) {
      await resolveIncident(currentModalIncidentId, "approve");
      liveAlertModalInstance.hide();
    }
  });

  document.getElementById("liveAlertRejectBtn").addEventListener("click", async () => {
    if (currentModalIncidentId !== null) {
      await resolveIncident(currentModalIncidentId, "reject");
      liveAlertModalInstance.hide();
    }
  });
}

async function loadIncidents() {
  try {
    const res = await fetch("/api/incidents");
    if (!res.ok) return;
    incidentsList = await res.json();
    renderIncidents();
  } catch (err) {
    console.error("Failed to load incidents:", err);
  }
}

function handleIncomingIncident(incident) {
  const exists = incidentsList.some((i) => i.id === incident.id);
  if (!exists) {
    incidentsList.unshift(incident);
  }
  renderIncidents();

  showToast(`Тревога ИИ #${incident.id}: ${incident.anomaly_type}`, "danger");

  currentModalIncidentId = incident.id;
  document.getElementById("liveAlertModalBody").innerHTML = `
    <img src="${incident.image_path}" alt="Incident snapshot" class="incident-img mb-3" />
    <div class="d-flex justify-content-between small mb-1">
      <span class="text-secondary">Камера:</span>
      <span class="fw-semibold">${incident.camera_id}</span>
    </div>
    <div class="d-flex justify-content-between small mb-1">
      <span class="text-secondary">Тип аномалии:</span>
      <span class="fw-semibold text-warning">${incident.anomaly_type}</span>
    </div>
    <div class="d-flex justify-content-between small">
      <span class="text-secondary">Уверенность модели:</span>
      <span class="fw-semibold">${Math.round(incident.confidence * 100)}%</span>
    </div>
  `;
  liveAlertModalInstance.show();
}

function handleUpdatedIncident(updated) {
  const idx = incidentsList.findIndex((i) => i.id === updated.id);
  if (idx >= 0) {
    incidentsList[idx] = updated;
  } else {
    incidentsList.unshift(updated);
  }
  renderIncidents();
}

async function resolveIncident(id, action) {
  try {
    const res = await fetch(`/api/incidents/${id}/${action}`, { method: "POST" });
    if (!res.ok) {
      showToast("Не удалось обновить инцидент", "danger");
      return;
    }
    const updated = await res.json();
    handleUpdatedIncident(updated);
    if (action === "approve") {
      showToast(`Инцидент #${id} одобрен: дозатор медикаментов включен на 5 сек`, "success");
    } else {
      showToast(`Инцидент #${id} отклонен`, "secondary");
    }
  } catch (err) {
    console.error("Incident action failed:", err);
    showToast("Ошибка соединения с сервером", "danger");
  }
}

function renderIncidents() {
  const pendingCount = incidentsList.filter((i) => i.status === "PENDING").length;
  const badge = document.getElementById("pendingIncidentsBadge");
  if (badge) {
    badge.textContent = pendingCount;
    badge.classList.toggle("d-none", pendingCount === 0);
  }

  const container = document.getElementById("incidentsContainer");
  if (!container) return;

  if (incidentsList.length === 0) {
    container.innerHTML = `
      <div class="col-12">
        <div class="card edge-card p-4 text-center text-secondary">
          Инцидентов пока нет. Нажмите «Симулировать тревогу ИИ» для проверки сценария.
        </div>
      </div>
    `;
    return;
  }

  container.innerHTML = incidentsList
    .map((inc) => {
      const timeStr = inc.created_at
        ? new Date(inc.created_at).toLocaleString("ru-RU")
        : "—";

      let statusBadge = `<span class="badge bg-warning text-dark">ОЖИДАЕТ РЕШЕНИЯ</span>`;
      if (inc.status === "APPROVED") {
        statusBadge = `<span class="badge bg-success">ОДОБРЕНО (${inc.approved_by || "оператор"})</span>`;
      } else if (inc.status === "REJECTED") {
        statusBadge = `<span class="badge bg-secondary">ОТКЛОНЕНО</span>`;
      }

      const actionsHtml =
        inc.status === "PENDING"
          ? `
            <div class="d-flex gap-2 mt-3">
              <button class="btn btn-success btn-sm flex-fill fw-semibold" onclick="resolveIncident(${inc.id}, 'approve')">
                <i class="bi bi-check-circle me-1"></i>Одобрить подачу лекарств (5 сек)
              </button>
              <button class="btn btn-secondary btn-sm" onclick="resolveIncident(${inc.id}, 'reject')">
                Отклонить
              </button>
            </div>
          `
          : "";

      return `
        <div class="col-md-6 col-xl-4">
          <div class="card edge-card p-3 h-100 d-flex flex-column justify-content-between">
            <div>
              <img src="${inc.image_path}" alt="Incident #${inc.id}" class="incident-img mb-3" />
              <div class="d-flex justify-content-between align-items-center mb-2">
                <span class="fw-bold">#${inc.id} · ${inc.anomaly_type}</span>
                ${statusBadge}
              </div>
              <div class="small text-secondary">
                Камера: <strong>${inc.camera_id}</strong> · Уверенность: <strong>${Math.round(inc.confidence * 100)}%</strong>
              </div>
              <div class="small text-secondary">${timeStr}</div>
            </div>
            ${actionsHtml}
          </div>
        </div>
      `;
    })
    .join("");
}
