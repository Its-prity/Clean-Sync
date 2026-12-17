import { api } from "./api.js";
import {
  confirmDialog,
  escapeHtml,
  renderNoDatasetEmptyState,
  setLoading,
  showToast,
} from "./ui.js";

function renderPreviewDiff(result) {
  if (!result.preview_changes || result.preview_changes.length === 0) {
    return `
      <div class="alert alert-info" style="margin:0;">
        No changes were triggered by the selected cleaning rules.
      </div>
    `;
  }

  const rowsHtml = result.preview_changes
    .map((item) => {
      const keys = Object.keys(item.before);
      const changedCols = new Set(
        item.changes_applied.map((c) => c.split(":")[1]).filter(Boolean)
      );

      const beforeText = keys
        .map((k) => `<span class="mono">${escapeHtml(k)}: ${escapeHtml(item.before[k] ?? "")}</span>`)
        .join("<br/>");

      const afterText = keys
        .map((k) => {
          const val = escapeHtml(item.after[k] ?? "");
          const highlighted = changedCols.has(k) ? `<span class="diff-changed">${val}</span>` : val;
          return `<span class="mono">${escapeHtml(k)}: ${highlighted}</span>`;
        })
        .join("<br/>");

      const badges = item.changes_applied
        .map((op) => `<span class="badge badge-info">${escapeHtml(op)}</span>`)
        .join(" ");

      const statusFlag = item.will_be_excluded
        ? `<div style="margin-top:6px;"><span class="badge badge-danger">Excluded from clean export</span></div>`
        : "";

      return `
        <tr>
          <td class="mono">${item.row_number}</td>
          <td>${beforeText}</td>
          <td>${afterText}${statusFlag}</td>
          <td>${badges}</td>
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
            <th>Original (Preserved)</th>
            <th>Proposed Cleaned Value</th>
            <th>Operations</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    </div>
  `;
}

export async function renderCleaningView(container, ctx) {
  const activeId = ctx.getActiveDatasetId();
  if (!activeId) {
    renderNoDatasetEmptyState(container, () => ctx.navigate("upload"));
    return;
  }

  let hasPreviewed = false;

  container.innerHTML = `
    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Configure Cleaning Rules</h2>
          <p class="card-subtitle">
            Review proposed changes first. Original uploaded values stay preserved until you confirm.
          </p>
        </div>
      </div>

      <div class="options-grid">
        <label class="option-tile">
          <input type="checkbox" id="opt-trim" checked />
          <div>
            <div class="option-title">Trim &amp; Collapse Whitespace</div>
            <div class="option-desc">Removes leading, trailing, and repeated spaces.</div>
          </div>
        </label>

        <label class="option-tile">
          <input type="checkbox" id="opt-casing" checked />
          <div>
            <div class="option-title">Normalize Text Casing</div>
            <div class="option-desc">Converts mapped names and countries to Title Case.</div>
          </div>
        </label>

        <label class="option-tile">
          <input type="checkbox" id="opt-email" checked />
          <div>
            <div class="option-title">Standardize Emails</div>
            <div class="option-desc">Trims and lowercases mapped email addresses.</div>
          </div>
        </label>

        <label class="option-tile">
          <input type="checkbox" id="opt-phone" checked />
          <div>
            <div class="option-title">Normalize Phone Formats</div>
            <div class="option-desc">Standardizes separators without inventing missing digits.</div>
          </div>
        </label>

        <label class="option-tile">
          <input type="checkbox" id="opt-dates" checked />
          <div>
            <div class="option-title">Standardize Dates</div>
            <div class="option-desc">Converts supported date formats to ISO YYYY-MM-DD.</div>
          </div>
        </label>

        <label class="option-tile">
          <input type="checkbox" id="opt-dedup" />
          <div>
            <div class="option-title">Exclude Duplicate Rows</div>
            <div class="option-desc">Moves 2nd+ duplicate rows to invalid/excluded export.</div>
          </div>
        </label>
      </div>

      <div class="two-col-grid" style="margin-top:16px;margin-bottom:0;">
        <div>
          <label for="opt-missing" style="display:block;font-size:13px;font-weight:600;margin-bottom:6px;">
            Missing Values Strategy
          </label>
          <select id="opt-missing" class="select-input" style="width:100%;">
            <option value="keep">Keep as missing (flagged in invalid export)</option>
            <option value="fill_default">Fill missing values with a placeholder</option>
            <option value="exclude_invalid">Exclude rows with missing values from clean export</option>
          </select>
        </div>

        <div id="missing-fill-wrap" class="hidden">
          <label for="opt-missing-fill" style="display:block;font-size:13px;font-weight:600;margin-bottom:6px;">
            Placeholder Value
          </label>
          <input type="text" id="opt-missing-fill" class="text-input" value="Unknown" maxlength="64" style="width:100%;" />
        </div>
      </div>

      <div class="action-row" style="margin-top:18px;">
        <button class="btn btn-primary" id="preview-clean-btn" type="button">Preview Changes</button>
        <button class="btn btn-success" id="apply-clean-btn" type="button" disabled>Confirm &amp; Apply Cleaning</button>
      </div>
    </div>

    <div class="card hidden" id="clean-preview-card">
      <div class="card-header">
        <div>
          <h2 class="card-title" id="clean-preview-title">Cleaning Preview</h2>
          <p class="card-subtitle" id="clean-preview-subtitle"></p>
        </div>
      </div>
      <div id="clean-preview-body"></div>
    </div>
  `;

  const missingSelect = container.querySelector("#opt-missing");
  const missingFillWrap = container.querySelector("#missing-fill-wrap");
  const previewBtn = container.querySelector("#preview-clean-btn");
  const applyBtn = container.querySelector("#apply-clean-btn");
  const previewCard = container.querySelector("#clean-preview-card");

  missingSelect.addEventListener("change", () => {
    missingFillWrap.classList.toggle("hidden", missingSelect.value !== "fill_default");
  });

  function readOptions(previewOnly) {
    return {
      trim_whitespace: container.querySelector("#opt-trim").checked,
      normalize_casing: container.querySelector("#opt-casing").checked,
      standardize_email: container.querySelector("#opt-email").checked,
      normalize_phone: container.querySelector("#opt-phone").checked,
      normalize_dates: container.querySelector("#opt-dates").checked,
      remove_duplicates: container.querySelector("#opt-dedup").checked,
      handle_missing: missingSelect.value,
      missing_fill_value: container.querySelector("#opt-missing-fill").value.trim() || "Unknown",
      preview_only: previewOnly,
    };
  }

  previewBtn.addEventListener("click", async () => {
    setLoading(true, "Generating cleaning preview...");
    try {
      const result = await api.cleanDataset(activeId, readOptions(true));
      hasPreviewed = true;
      applyBtn.disabled = false;

      previewCard.classList.remove("hidden");
      container.querySelector("#clean-preview-title").textContent =
        `Preview: ${result.affected_rows_count} row(s) affected`;
      container.querySelector("#clean-preview-subtitle").textContent =
        `${result.excluded_rows_count} row(s) marked for exclusion. No database changes saved yet.`;
      container.querySelector("#clean-preview-body").innerHTML = renderPreviewDiff(result);
      showToast("Cleaning preview ready. Review changes before applying.", "info");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setLoading(false);
    }
  });

  applyBtn.addEventListener("click", async () => {
    if (!hasPreviewed) return;
    const confirmed = await confirmDialog({
      title: "Apply Cleaning Operations",
      message:
        "Save cleaned values to this dataset? Your original uploaded CSV and raw row values remain preserved separately.",
      confirmLabel: "Apply Cleaning",
    });
    if (!confirmed) return;

    setLoading(true, "Applying cleaning operations and recalculating quality report...");
    try {
      const result = await api.cleanDataset(activeId, readOptions(false));
      await ctx.refreshDatasets(activeId);
      container.querySelector("#clean-preview-title").textContent =
        `Applied Cleaning (${result.affected_rows_count} row(s) updated)`;
      container.querySelector("#clean-preview-subtitle").textContent =
        `Updated Quality Score: ${result.quality_score}%. View Reports to export CSVs.`;
      container.querySelector("#clean-preview-body").innerHTML = `
        <div class="alert alert-success">
          Cleaning applied successfully! New Quality Score: <strong>${result.quality_score}%</strong>.
          <button class="btn btn-secondary btn-sm" id="clean-go-reports" type="button" style="margin-left:10px;">
            Go to Reports &amp; Export &rarr;
          </button>
        </div>
        ${renderPreviewDiff(result)}
      `;
      container.querySelector("#clean-go-reports")?.addEventListener("click", () => {
        ctx.navigate("reports");
      });
      showToast("Dataset cleaned and report updated.", "success");
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setLoading(false);
    }
  });
}

