import { api } from "./api.js";
import { escapeHtml, renderNoDatasetEmptyState, setLoading, showToast } from "./ui.js";

export async function renderAnalysisView(container, ctx) {
  const activeId = ctx.getActiveDatasetId();
  if (!activeId) {
    renderNoDatasetEmptyState(container, () => ctx.navigate("upload"));
    return;
  }

  let selectedFilter = "all";

  async function loadAndRender() {
    setLoading(true, "Analyzing dataset quality...");
    try {
      const analysis = await api.analyzeDataset(activeId);
      await ctx.refreshDatasets(activeId);

      const categories = Object.keys(analysis.issues_by_category);

      const renderFilteredTable = () => {
        const filtered =
          selectedFilter === "all"
            ? analysis.issues
            : analysis.issues.filter((i) => i.issue_type === selectedFilter);

        if (filtered.length === 0) {
          return `
            <div class="alert alert-success" style="margin:0;">
              No data quality issues detected for the selected filter.
            </div>
          `;
        }

        const rowsHtml = filtered
          .map((issue) => {
            const sevBadge =
              issue.severity === "error"
                ? `<span class="badge badge-danger">error</span>`
                : `<span class="badge badge-warning">warning</span>`;
            return `
              <tr>
                <td class="mono">${issue.row_number}</td>
                <td class="mono"><strong>${escapeHtml(issue.column_name)}</strong></td>
                <td><span class="badge badge-neutral">${escapeHtml(issue.issue_type.replaceAll("_", " "))}</span></td>
                <td>${sevBadge}</td>
                <td class="mono">${issue.original_value === null ? "<em>empty</em>" : escapeHtml(issue.original_value)}</td>
                <td class="mono">${issue.suggested_value ? `<span class="diff-changed">${escapeHtml(issue.suggested_value)}</span>` : "<em>Manual review</em>"}</td>
              </tr>
            `;
          })
          .join("");

        return `
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Row #</th>
                  <th>Column</th>
                  <th>Issue Type</th>
                  <th>Severity</th>
                  <th>Original Value</th>
                  <th>Suggested Correction</th>
                </tr>
              </thead>
              <tbody>${rowsHtml}</tbody>
            </table>
          </div>
        `;
      };

      const maxIssueCount = Math.max(1, ...Object.values(analysis.issues_by_category));
      const categoryBarsHtml =
        categories.length === 0
          ? `<p class="card-subtitle">Zero issues detected.</p>`
          : categories
              .map((cat) => {
                const count = analysis.issues_by_category[cat];
                const pct = (count / maxIssueCount) * 100;
                return `
                  <div class="bar-row">
                    <div class="bar-meta">
                      <span>${escapeHtml(cat.replaceAll("_", " "))}</span>
                      <strong>${count}</strong>
                    </div>
                    <div class="bar-track"><div class="bar-fill" style="width:${pct.toFixed(1)}%"></div></div>
                  </div>
                `;
              })
              .join("");

      const filterOptionsHtml = [
        `<option value="all">All Issue Types (${analysis.total_issues})</option>`,
        ...categories.map(
          (cat) =>
            `<option value="${escapeHtml(cat)}">${escapeHtml(cat.replaceAll("_", " "))} (${analysis.issues_by_category[cat]})</option>`
        ),
      ].join("");

      container.innerHTML = `
        ${
          analysis.note
            ? `<div class="alert alert-warning">
                ${escapeHtml(analysis.note)}
                <button class="btn btn-secondary btn-sm" id="analysis-map-btn" type="button" style="margin-left:10px;">Map Schema</button>
              </div>`
            : ""
        }

        <div class="stats-grid">
          <div class="stat-card">
            <div class="stat-label">Quality Score</div>
            <div class="stat-value text-accent">${analysis.quality_score}%</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Total Records</div>
            <div class="stat-value">${analysis.total_records}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Valid Records</div>
            <div class="stat-value text-success">${analysis.valid_records}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Invalid Records</div>
            <div class="stat-value text-danger">${analysis.invalid_records}</div>
          </div>
          <div class="stat-card">
            <div class="stat-label">Duplicate Records</div>
            <div class="stat-value text-warning">${analysis.duplicate_records}</div>
          </div>
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">Issues by Category</h2>
              <p class="card-subtitle">Non-destructive scan — original records remain untouched</p>
            </div>
            <div class="action-row">
              <button class="btn btn-secondary btn-sm" id="rerun-analysis-btn" type="button">Re-run Analysis</button>
              <button class="btn btn-primary btn-sm" id="go-cleaning-btn" type="button">Open Cleaning Workspace &rarr;</button>
            </div>
          </div>
          ${categoryBarsHtml}
        </div>

        <div class="card">
          <div class="card-header">
            <div>
              <h2 class="card-title">Detected Validation Issues (${analysis.total_issues})</h2>
              <p class="card-subtitle">Every flagged cell includes row number, column, original value, and suggested fix</p>
            </div>
            <select class="select-input" id="issue-filter-select">${filterOptionsHtml}</select>
          </div>
          <div id="issues-table-container">
            ${renderFilteredTable()}
          </div>
        </div>
      `;

      container.querySelector("#analysis-map-btn")?.addEventListener("click", () => ctx.navigate("upload"));
      container.querySelector("#rerun-analysis-btn")?.addEventListener("click", loadAndRender);
      container.querySelector("#go-cleaning-btn")?.addEventListener("click", () => ctx.navigate("cleaning"));
      container.querySelector("#issue-filter-select")?.addEventListener("change", (e) => {
        selectedFilter = e.target.value;
        container.querySelector("#issues-table-container").innerHTML = renderFilteredTable();
      });
    } catch (err) {
      container.innerHTML = `<div class="alert alert-danger">Analysis failed: ${escapeHtml(err.message)}</div>`;
      showToast(err.message, "error");
    } finally {
      setLoading(false);
    }
  }

  await loadAndRender();
}

