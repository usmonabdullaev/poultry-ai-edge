const DEVICE_LABELS = {
  feeder: "Кормушка (Coil 0)",
  water: "Поение (Coil 1)",
  lighting: "Освещение (Coil 3)",
};

let schedulesList = [];

function initSchedulesUI() {
  const form = document.getElementById("scheduleForm");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      name: document.getElementById("schedName").value.trim(),
      device: document.getElementById("schedDevice").value,
      cron_time: document.getElementById("schedTime").value,
      duration_sec: parseInt(document.getElementById("schedDuration").value, 10),
    };

    try {
      const res = await fetch("/api/schedules", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        showToast("Ошибка создания расписания", "danger");
        return;
      }
      form.reset();
      document.getElementById("schedTime").value = "08:00";
      document.getElementById("schedDuration").value = "60";
      showToast("Расписание сохранено", "success");
      await loadSchedules();
    } catch (err) {
      showToast("Нет связи с сервером", "danger");
    }
  });
}

async function loadSchedules() {
  try {
    const res = await fetch("/api/schedules");
    if (!res.ok) return;
    schedulesList = await res.json();
    renderSchedules();
  } catch (err) {
    console.error("Failed to load schedules:", err);
  }
}

async function toggleSchedule(id) {
  try {
    const res = await fetch(`/api/schedules/${id}/toggle`, { method: "PATCH" });
    if (res.ok) {
      await loadSchedules();
    }
  } catch (err) {
    showToast("Ошибка переключения расписания", "danger");
  }
}

async function deleteSchedule(id) {
  try {
    const res = await fetch(`/api/schedules/${id}`, { method: "DELETE" });
    if (res.ok) {
      showToast("Расписание удалено", "secondary");
      await loadSchedules();
    }
  } catch (err) {
    showToast("Ошибка удаления расписания", "danger");
  }
}

function renderSchedules() {
  const tbody = document.getElementById("schedulesTableBody");
  if (!tbody) return;

  if (schedulesList.length === 0) {
    tbody.innerHTML = `
      <tr>
        <td colspan="6" class="text-center text-secondary py-4">
          Расписания не заданы. Добавьте задачу в форме слева.
        </td>
      </tr>
    `;
    return;
  }

  tbody.innerHTML = schedulesList
    .map((s) => {
      const deviceLabel = DEVICE_LABELS[s.device] || s.device;
      return `
        <tr>
          <td class="fw-semibold">${s.name}</td>
          <td>${deviceLabel}</td>
          <td><span class="badge bg-dark border border-secondary">${s.cron_time}</span></td>
          <td>${s.duration_sec} сек</td>
          <td>
            <div class="form-check form-switch">
              <input
                class="form-check-input"
                type="checkbox"
                ${s.enabled ? "checked" : ""}
                onchange="toggleSchedule(${s.id})"
              />
            </div>
          </td>
          <td class="text-end">
            <button class="btn btn-outline-danger btn-sm" onclick="deleteSchedule(${s.id})" title="Удалить">
              <i class="bi bi-trash"></i>
            </button>
          </td>
        </tr>
      `;
    })
    .join("");
}
