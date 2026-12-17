import { api } from "./api.js";
import {
  confirmDialog,
  escapeHtml,
  formatDateTime,
  setLoading,
  showToast,
  statusBadgeHtml,
} from "./ui.js";

function renderHealthDonut(validCount, invalidCount, duplicateCount) {
  const total = validCount + invalidCount;
  if (total === 0) {
    return `<p class="card-subtitle">Upload and analyze a CSV file to view record health distribution.</p>`;
  }

  const nonDupInvalid = Math.max(0, invalidCount - duplicateCount);
  const validPct = (validCount / total) * 100;
  const nonDupInvalidPct = (nonDupInvalid / total) * 100;
  const dupPct = (duplicateCount / total) * 100;

  const radius = 52;
  const circumference = 2 * Math.PI * radius;

  const validLen = (validPct / 100) * circumference;
  const invalidLen = (nonDupInvalidPct / 100) * circumference;
  const dupLen = (dupPct / 100) * circumference;

  return `
    <div class="donut-layout">
      <svg width="140" height="140" viewBox="0 0 140 140" role="img" aria-label="Record quality breakdown">
        <circle cx="70" cy="70" r="${radius}" fill="none" stroke="#f1f5f9" stroke-width="18"></circle>
        <circle cx="70" cy="70" r="${radius}" fill="none" stroke="#059669" stroke-width="18"
          stroke-dasharray="${validLen} ${circumference}"
          transform="rotate(-90 70 70)"></circle>
        <circle cx="70" cy="70" r="${radius}" fill="none" stroke="#dc2626" stroke-width="18"
          stroke-dasharray="${invalidLen} ${circumference}"
          stroke-dashoffset="${-validLen}"
          transform="rotate(-90 70 70)"></circle>
        <circle cx="70" cy="70" r="${radius}" fill="none" stroke="#d97706" stroke-width="18"
          stroke-dasharray="${dupLen} ${circumference}"
          stroke-dashoffset="${-(validLen + invalidLen)}"
          transform="rotate(-90 70 70)"></circle>
        <text x="70" y="68" text-anchor="middle" font-size="18" font-weight="700" fill="#0f172a">
          ${Math.round(validPct)}%
        </text>
        <text x="70" y="84" text-anchor="middle" font-size="11" fill="#64748b">Valid</text>
      </svg>

      <div class="legend-list">
        <div class="legend-item">
          <span class="legend-swatch" style="background:#059669"></span>
          <span>Valid Records: <strong>${validCount}</strong> (${validPct.toFixed(1)}%)</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background:#dc2626"></span>
          <span>Invalid (Validation Errors): <strong>${nonDupInvalid}</strong> (${nonDupInvalidPct.toFixed(1)}%)</span>
        </div>
        <div class="legend-item">
          <span class="legend-swatch" style="background:#d97706"></span>
          <span>Duplicate Records: <strong>${duplicateCount}</strong> (${dupPct.toFixed(1)}%)</span>
        </div>
      </div>
    </div>
  `;
}

export async function renderDashboardView(container, ctx) {
  setLoading(true, "Loading dashboard metrics...");
  try {
    const data = await api.getDashboard();

    const activitiesRows =
      data.recent_activities.length === 0
        ? `<tr><td colspan="6" style="text-align:center;color:#64748b;padding:24px;">No datasets uploaded yet.</td></tr>`
        : data.recent_activities
            .map((item) => {
              const scoreText =
                item.quality_score !== null && item.quality_score !== undefined
                  ? `${item.quality_score}%`
                  : "Not analyzed";
              return `
                <tr>
                  <td><strong>${escapeHtml(item.filename)}</strong></td>
                  <td>${item.row_count}</td>
                  <td>${statusBadgeHtml(item.status)}</td>
                  <td>${escapeHtml(scoreText)}</td>
                  <td>${escapeHtml(formatDateTime(item.updated_at))}</td>
                  <td>
                    <div class="action-row">
                      <button class="btn btn-secondary btn-sm js-open-ds" data-id="${item.dataset_id}" type="button">Open</button>
                      <button class="btn btn-danger-outline btn-sm js-del-ds" data-id="${item.dataset_id}" data-name="${escapeHtml(item.filename)}" type="button">Delete</button>
                    </div>
                  </td>
                </tr>
              `;
            })
            .join("");

    const total = Math.max(1, data.total_records_processed);

    container.innerHTML = `
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-label">Uploaded Datasets</div>
          <div class="stat-value">${data.total_datasets}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Records Processed</div>
          <div class="stat-value">${data.total_records_processed}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Valid Records</div>
          <div class="stat-value text-success">${data.valid_records}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Invalid Records</div>
          <div class="stat-value text-danger">${data.invalid_records}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Duplicate Records</div>
          <div class="stat-value text-warning">${data.duplicate_records}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Avg Quality Score</div>
          <div class="stat-value text-accent">${data.average_quality_score}%</div>
        </div>
      </div>

      <div class="two-col-grid">
        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">Record Health Distribution</h2>
              <p class="card-subtitle">Calculated directly from stored validation outcomes</p>
            </div>
          </div>
          ${renderHealthDonut(data.valid_records, data.invalid_records, data.duplicate_records)}
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">Quality Breakdown</h2>
              <p class="card-subtitle">Proportion across all ${data.total_records_processed} records</p>
            </div>
            <button class="btn btn-primary btn-sm" id="dash-upload-btn" type="button">+ Upload CSV</button>
          </div>
          <div class="bar-row">
            <div class="bar-meta"><span>Valid</span><span>${data.valid_records} / ${data.total_records_processed}</span></div>
            <div class="bar-track"><div class="bar-fill success" style="width:${((data.valid_records / total) * 100).toFixed(1)}%"></div></div>
          </div>
          <div class="bar-row">
            <div class="bar-meta"><span>Invalid</span><span>${data.invalid_records} / ${data.total_records_processed}</span></div>
            <div class="bar-track"><div class="bar-fill danger" style="width:${((data.invalid_records / total) * 100).toFixed(1)}%"></div></div>
          </div>
          <div class="bar-row">
            <div class="bar-meta"><span>Duplicates</span><span>${data.duplicate_records} / ${data.total_records_processed}</span></div>
            <div class="bar-track"><div class="bar-fill warning" style="width:${((data.duplicate_records / total) * 100).toFixed(1)}%"></div></div>
          </div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Recent Processing Activities</h2>
            <p class="card-subtitle">Latest uploaded and cleaned customer datasets</p>
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Filename</th>
                <th>Rows</th>
                <th>Status</th>
                <th>Quality Score</th>
                <th>Last Updated</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>${activitiesRows}</tbody>
          </table>
        </div>
      </div>
    `;

    container.querySelector("#dash-upload-btn")?.addEventListener("click", () => {
      ctx.navigate("upload");
    });

    container.querySelectorAll(".js-open-ds").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.id);
        await ctx.selectDataset(id);
        ctx.navigate("analysis");
      });
    });

    container.querySelectorAll(".js-del-ds").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const id = Number(btn.dataset.id);
        const name = btn.dataset.name;
        const confirmed = await confirmDialog({
          title: "Delete Dataset",
          message: `Permanently delete "${name}" and all associated records, validation issues, and reports?`,
          confirmLabel: "Delete Dataset",
          danger: true,
        });
        if (!confirmed) return;

        setLoading(true, "Deleting dataset...");
        try {
          await api.deleteDataset(id);
          showToast(`Deleted "${name}".`, "success");
          await ctx.refreshDatasets(ctx.getActiveDatasetId() === id ? null : ctx.getActiveDatasetId());
          await renderDashboardView(container, ctx);
        } catch (err) {
          showToast(err.message, "error");
        } finally {
          setLoading(false);
        }
      });
    });
  } catch (err) {
    container.innerHTML = `<div class="alert alert-danger">Failed to load dashboard: ${escapeHtml(err.message)}</div>`;
  } finally {
    setLoading(false);
  }
}

