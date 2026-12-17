import { api } from "./api.js";
import {
  escapeHtml,
  formatDateTime,
  renderNoDatasetEmptyState,
  setLoading,
  showToast,
  statusBadgeHtml,
} from "./ui.js";

export async function renderReportsView(container, ctx) {
  const activeId = ctx.getActiveDatasetId();
  if (!activeId) {
    renderNoDatasetEmptyState(container, () => ctx.navigate("upload"));
    return;
  }

  setLoading(true, "Loading data quality report...");
  try {
    const report = await api.getReport(activeId);

    const issueEntries = Object.entries(report.issues_by_category);
    const issuesHtml =
      issueEntries.length === 0
        ? `<p class="card-subtitle">No issues recorded in the latest scan.</p>`
        : `
          <div class="table-wrap">
            <table>
              <thead><tr><th>Issue Category</th><th>Count</th></tr></thead>
              <tbody>
                ${issueEntries
                  .map(
                    ([cat, cnt]) =>
                      `<tr><td>${escapeHtml(cat.replaceAll("_", " "))}</td><td><strong>${cnt}</strong></td></tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        `;

    const opsHtml =
      report.operations_summary.length === 0
        ? `<p class="card-subtitle">No cleaning operations have been applied yet.</p>`
        : `
          <div class="table-wrap">
            <table>
              <thead><tr><th>Operation</th><th>Affected Rows</th><th>Timestamp</th></tr></thead>
              <tbody>
                ${report.operations_summary
                  .map(
                    (op) => `
                      <tr>
                        <td><span class="badge badge-info">${escapeHtml(op.operation_type)}</span></td>
                        <td>${op.affected_rows_count}</td>
                        <td>${escapeHtml(formatDateTime(op.created_at))}</td>
                      </tr>
                    `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        `;

    container.innerHTML = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Data Quality Report: ${escapeHtml(report.filename)}</h2>
            <p class="card-subtitle">Generated at ${escapeHtml(formatDateTime(report.generated_at))}</p>
          </div>
          ${statusBadgeHtml(report.status)}
        </div>

        <div class="stats-grid" style="margin-bottom:14px;">
          <div class="stat-card">
            <div class="stat-label">Quality Score</div>
            <div class="stat-value text-accent">${report.quality_score}%</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Total Records</div>
            <div class="stat-value">${report.total_records}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Valid Records</div>
            <div class="stat-value text-success">${report.valid_records}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Invalid Records</div>
            <div class="stat-value text-danger">${report.invalid_records}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Duplicates</div>
            <div class="stat-value text-warning">${report.duplicate_records}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Missing Values</div>
            <div class="stat-value">${report.missing_values_count}</div>
          </div>
        </div>

        <div class="alert alert-info" style="margin-bottom:0;">
          <strong>Scoring Formula:</strong> <span class="mono">${escapeHtml(report.score_formula)}</span>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Export Deliverables</h2>
            <p class="card-subtitle">
              All CSV exports are sanitized against spreadsheet formula injection; original uploaded CSV remains preserved.
            </p>
          </div>
        </div>
        <div class="action-row">
          <a class="btn btn-primary" href="${api.exportUrl(report.dataset_id, "cleaned")}" download>
            Download Cleaned CSV
          </a>
          <a class="btn btn-secondary" href="${api.exportUrl(report.dataset_id, "invalid")}" download>
            Download Invalid Records CSV
          </a>
          <a class="btn btn-secondary" href="${api.exportUrl(report.dataset_id, "report")}" download>
            Download Quality Report (JSON)
          </a>
        </div>
      </div>

      <div class="two-col-grid">
        <div class="card">
          <div class="card-header"><h2 class="card-title">Issues by Category</h2></div>
          ${issuesHtml}
        </div>
        <div class="card">
          <div class="card-header"><h2 class="card-title">Cleaning Operations Applied</h2></div>
          ${opsHtml}
        </div>
      </div>
    `;
  } catch (err) {
    container.innerHTML = `<div class="alert alert-danger">Failed to load report: ${escapeHtml(err.message)}</div>`;
    showToast(err.message, "error");
  } finally {
    setLoading(false);
  }
}

