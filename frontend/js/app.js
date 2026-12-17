import { api } from "./api.js";
import { renderAnalysisView } from "./analysis.js";
import { renderCleaningView } from "./cleaning.js";
import { renderDashboardView } from "./dashboard.js";
import { renderReportsView } from "./reports.js";
import {
  confirmDialog,
  escapeHtml,
  formatBytes,
  formatDateTime,
  setLoading,
  showToast,
  statusBadgeHtml,
} from "./ui.js";
import { renderUploadView } from "./upload.js";

const VIEW_META = {
  dashboard: {
    title: "Dashboard",
    subtitle: "Overview of uploaded datasets and record health",
  },
  upload: {
    title: "Upload Dataset",
    subtitle: "Upload CSV files, inspect rows, and map columns to the standard schema",
  },
  analysis: {
    title: "Data Analysis",
    subtitle: "Inspect detected data quality issues without modifying original data",
  },
  cleaning: {
    title: "Cleaning Workspace",
    subtitle: "Preview and confirm standardized cleaning transformations",
  },
  reports: {
    title: "Reports & Export",
    subtitle: "Review quality scores and export formula-safe CSV deliverables",
  },
  settings: {
    title: "Settings",
    subtitle: "Platform configuration, scoring rules, and dataset management",
  },
};

const state = {
  currentView: "dashboard",
  activeDatasetId: null,
  datasets: [],
};

function updateTopbarDatasets() {
  const select = document.getElementById("active-dataset-select");
  const deleteBtn = document.getElementById("delete-active-dataset-btn");

  if (state.datasets.length === 0) {
    select.innerHTML = `<option value="">No datasets uploaded</option>`;
    state.activeDatasetId = null;
    deleteBtn.disabled = true;
    return;
  }

  if (!state.datasets.some((d) => d.id === state.activeDatasetId)) {
    state.activeDatasetId = state.datasets[0].id;
  }

  select.innerHTML = state.datasets
    .map(
      (d) =>
        `<option value="${d.id}" ${d.id === state.activeDatasetId ? "selected" : ""}>
          #${d.id} · ${escapeHtml(d.filename)} (${d.row_count} rows)
        </option>`
    )
    .join("");

  deleteBtn.disabled = !state.activeDatasetId;
}

async function refreshDatasets(preferredId = state.activeDatasetId) {
  state.datasets = await api.listDatasets();
  if (preferredId !== undefined) {
    state.activeDatasetId = preferredId;
  }
  updateTopbarDatasets();
}

async function renderSettingsView(container) {
  setLoading(true, "Loading platform settings...");
  try {
    const [settingsData, datasets] = await Promise.all([api.getSettings(), api.listDatasets()]);

    const rowsHtml =
      datasets.length === 0
        ? `<tr><td colspan="5" style="text-align:center;color:#64748b;padding:20px;">No stored datasets.</td></tr>`
        : datasets
            .map(
              (ds) => `
              <tr>
                <td><strong>${escapeHtml(ds.filename)}</strong></td>
                <td>${ds.row_count} rows &middot; ${formatBytes(ds.file_size_bytes)}</td>
                <td>${statusBadgeHtml(ds.status)}</td>
                <td>${escapeHtml(formatDateTime(ds.created_at))}</td>
                <td>
                  <button class="btn btn-danger-outline btn-sm js-settings-del" data-id="${ds.id}" data-name="${escapeHtml(ds.filename)}" type="button">
                    Delete
                  </button>
                </td>
              </tr>
            `
            )
            .join("");

    container.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Application Configuration</h2>
            <p class="card-subtitle">Active environment limits loaded from backend configuration</p>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <tbody>
              <tr><th>Application</th><td>${escapeHtml(settingsData.app_name)} (${escapeHtml(settingsData.app_env)})</td></tr>
              <tr><th>Database Dialect</th><td class="mono">${escapeHtml(settingsData.database_dialect)}</td></tr>
              <tr><th>Max Upload Size</th><td>${settingsData.max_upload_size_mb} MB</td></tr>
              <tr><th>Max Preview Rows</th><td>${settingsData.max_preview_rows} rows</td></tr>
              <tr><th>Standard Customer Schema</th><td class="mono">${escapeHtml(settingsData.standard_schema_fields.join(", "))}</td></tr>
              <tr><th>Quality Score Formula</th><td class="mono">${escapeHtml(settingsData.score_formula)}</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Stored Datasets &amp; Data Lifecycle</h2>
            <p class="card-subtitle">Remove uploaded datasets and associated database records when no longer needed</p>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Filename</th>
                <th>Size</th>
                <th>Status</th>
                <th>Uploaded</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelectorAll(".js-settings-del").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.id);
        const name = btn.dataset.name;
        const confirmed = await confirmDialog({
          title: "Delete Dataset",
          message: `Permanently delete "${name}" and all associated records from CleanSync?`,
          confirmLabel: "Delete",
          danger: true,
        });
        if (!confirmed) return;

        setLoading(true, "Deleting dataset...");
        try {
          await api.deleteDataset(id);
          showToast(`Deleted "${name}".`, "success");
          await refreshDatasets(state.activeDatasetId === id ? null : state.activeDatasetId);
          await renderSettingsView(container);
        } catch (err) {
          showToast(err.message, "error");
        } finally {
          setLoading(false);
        }
      });
    });
  } catch (err) {
    container.innerHTML = `<div class="alert alert-danger">Failed to load settings: ${escapeHtml(err.message)}</div>`;
  } finally {
    setLoading(false);
  }
}

async function renderCurrentView() {
  const viewName = state.currentView;
  const meta = VIEW_META[viewName];

  document.getElementById("page-title").textContent = meta.title;
  document.getElementById("page-subtitle").textContent = meta.subtitle;

  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === viewName);
  });

  document.querySelectorAll(".view-section").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${viewName}`);
  });

  const container = document.getElementById(`view-${viewName}`);
  const ctx = {
    navigate,
    getActiveDatasetId: () => state.activeDatasetId,
    refreshDatasets,
    selectDataset: async (id) => {
      state.activeDatasetId = id;
      updateTopbarDatasets();
    },
  };

  if (viewName === "dashboard") await renderDashboardView(container, ctx);
  else if (viewName === "upload") await renderUploadView(container, ctx);
  else if (viewName === "analysis") await renderAnalysisView(container, ctx);
  else if (viewName === "cleaning") await renderCleaningView(container, ctx);
  else if (viewName === "reports") await renderReportsView(container, ctx);
  else if (viewName === "settings") await renderSettingsView(container);
}

async function navigate(viewName) {
  if (!VIEW_META[viewName]) return;
  state.currentView = viewName;
  document.getElementById("sidebar")?.classList.remove("open");
  await renderCurrentView();
}

async function checkApiHealth() {
  const pill = document.getElementById("api-health-pill");
  try {
    const res = await api.getHealth();
    pill.innerHTML = `<span class="dot dot-ok"></span><span>API: ${escapeHtml(res.status)} (${escapeHtml(res.database)})</span>`;
  } catch {
    pill.innerHTML = `<span class="dot dot-error"></span><span>API unreachable</span>`;
  }
}

async function initApp() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => navigate(btn.dataset.view));
  });

  document.getElementById("mobile-menu-btn")?.addEventListener("click", () => {
    document.getElementById("sidebar")?.classList.toggle("open");
  });

  document.getElementById("active-dataset-select")?.addEventListener("change", async (e) => {
    state.activeDatasetId = e.target.value ? Number(e.target.value) : null;
    updateTopbarDatasets();
    await renderCurrentView();
  });

  document.getElementById("delete-active-dataset-btn")?.addEventListener("click", async () => {
    const ds = state.datasets.find((d) => d.id === state.activeDatasetId);
    if (!ds) return;
    const confirmed = await confirmDialog({
      title: "Delete Active Dataset",
      message: `Permanently delete "${ds.filename}" and all associated records, issues, and reports?`,
      confirmLabel: "Delete Dataset",
      danger: true,
    });
    if (!confirmed) return;

    setLoading(true, "Deleting dataset...");
    try {
      await api.deleteDataset(ds.id);
      showToast(`Deleted "${ds.filename}".`, "success");
      await refreshDatasets(null);
      await renderCurrentView();
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setLoading(false);
    }
  });

  await Promise.all([checkApiHealth(), refreshDatasets()]);
  await renderCurrentView();
}

initApp();

