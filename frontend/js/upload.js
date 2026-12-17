import { api } from "./api.js";
import { escapeHtml, formatBytes, setLoading, showToast, statusBadgeHtml } from "./ui.js";

const STANDARD_FIELDS = [
  { value: "", label: "-- Keep unmapped --" },
  { value: "full_name", label: "full_name (Customer Name)" },
  { value: "email", label: "email (Email Address)" },
  { value: "phone", label: "phone (Phone Number)" },
  { value: "signup_date", label: "signup_date (Date)" },
  { value: "country", label: "country (Country)" },
];

function renderPreviewTable(columns, rows) {
  if (!rows || rows.length === 0) {
    return `<p class="card-subtitle">No preview rows available.</p>`;
  }

  const headHtml = columns.map((col) => `<th>${escapeHtml(col)}</th>`).join("");
  const bodyHtml = rows
    .map((row, idx) => {
      const cells = columns
        .map((col) => `<td class="mono">${escapeHtml(row[col] ?? "")}</td>`)
        .join("");
      return `<tr><td class="mono">${idx + 1}</td>${cells}</tr>`;
    })
    .join("");

  return `
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>#</th>${headHtml}</tr>
        </thead>
        <tbody>${bodyHtml}</tbody>
      </table>
    </div>
  `;
}

export async function renderUploadView(container, ctx) {
  const activeId = ctx.getActiveDatasetId();
  let activeDataset = null;
  let previewData = null;

  if (activeId) {
    setLoading(true, "Loading dataset preview...");
    try {
      [activeDataset, previewData] = await Promise.all([
        api.getDataset(activeId),
        api.previewDataset(activeId, 20, false),
      ]);
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setLoading(false);
    }
  }

  const mappingSectionHtml = activeDataset
    ? `
      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Schema Mapping</h2>
            <p class="card-subtitle">
              Explicitly map uploaded columns to CleanSync standard fields. Unrelated columns are never guessed automatically.
            </p>
          </div>
          ${statusBadgeHtml(activeDataset.status)}
        </div>

        <div class="mapping-grid" id="schema-mapping-grid">
          ${activeDataset.original_columns
            .map((col) => {
              const currentTarget = activeDataset.schema_mapping?.[col] || "";
              const optionsHtml = STANDARD_FIELDS.map(
                (f) =>
                  `<option value="${escapeHtml(f.value)}" ${currentTarget === f.value ? "selected" : ""}>${escapeHtml(f.label)}</option>`
              ).join("");
              return `
                <div class="mapping-row">
                  <label class="mono"><strong>${escapeHtml(col)}</strong></label>
                  <select class="select-input js-map-select" data-col="${escapeHtml(col)}">
                    ${optionsHtml}
                  </select>
                </div>
              `;
            })
            .join("")}
        </div>

        <div class="action-row" style="margin-top:16px;">
          <button class="btn btn-primary" id="save-mapping-btn" type="button">Save Schema Mapping</button>
          <button class="btn btn-secondary" id="go-analysis-btn" type="button">Go to Data Analysis &rarr;</button>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <div>
            <h2 class="card-title">Original Data Preview (${escapeHtml(activeDataset.filename)})</h2>
            <p class="card-subtitle">
              Showing first ${previewData.preview_rows.length} of ${activeDataset.row_count} records
              &middot; ${activeDataset.column_count} columns &middot; ${formatBytes(activeDataset.file_size_bytes)}
            </p>
          </div>
        </div>
        ${renderPreviewTable(previewData.columns, previewData.preview_rows)}
      </div>
    `
    : "";

  container.innerHTML = `
    <div class="card">
      <div class="card-header">
        <div>
          <h2 class="card-title">Upload Customer CSV File</h2>
          <p class="card-subtitle">Files are validated for size, encoding, and CSV structure. Original files are preserved intact.</p>
        </div>
      </div>

      <div class="dropzone" id="csv-dropzone" tabindex="0" role="button" aria-label="Upload CSV file">
        <input type="file" id="csv-file-input" accept=".csv,text/csv" class="hidden" />
        <div class="dropzone-title">Drop your CSV file here, or click to browse</div>
        <div class="dropzone-hint">Supports UTF-8 / Latin-1 CSV files up to configured size limit</div>
      </div>
      <div id="upload-error-box" class="alert alert-danger hidden" style="margin-top:14px;"></div>
    </div>

    ${mappingSectionHtml}
  `;

  const dropzone = container.querySelector("#csv-dropzone");
  const fileInput = container.querySelector("#csv-file-input");
  const errorBox = container.querySelector("#upload-error-box");

  async function handleFileUpload(file) {
    if (!file) return;
    errorBox.classList.add("hidden");
    setLoading(true, `Uploading and validating "${file.name}"...`);

    try {
      const result = await api.uploadCsv(file);
      showToast(`Uploaded "${result.dataset.filename}" (${result.dataset.row_count} rows).`, "success");
      await ctx.refreshDatasets(result.dataset.id);
      await renderUploadView(container, ctx);
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.classList.remove("hidden");
      showToast(err.message, "error");
    } finally {
      setLoading(false);
    }
  }

  dropzone.addEventListener("click", () => fileInput.click());
  dropzone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") fileInput.click();
  });

  fileInput.addEventListener("change", (e) => {
    handleFileUpload(e.target.files?.[0]);
  });

  dropzone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropzone.classList.add("dragover");
  });
  dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
  dropzone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    handleFileUpload(e.dataTransfer?.files?.[0]);
  });

  container.querySelector("#save-mapping-btn")?.addEventListener("click", async () => {
    const selects = container.querySelectorAll(".js-map-select");
    const mapping = {};
    const usedTargets = new Set();

    for (const sel of selects) {
      const target = sel.value;
      if (!target) continue;
      if (usedTargets.has(target)) {
        showToast(`Standard field "${target}" cannot be mapped to more than one column.`, "error");
        return;
      }
      usedTargets.add(target);
      mapping[sel.dataset.col] = target;
    }

    if (Object.keys(mapping).length === 0) {
      showToast("Select at least one standard field mapping before saving.", "error");
      return;
    }

    setLoading(true, "Validating and saving schema mapping...");
    try {
      await api.mapSchema(activeDataset.id, mapping);
      showToast("Schema mapping saved.", "success");
      await ctx.refreshDatasets(activeDataset.id);
      await renderUploadView(container, ctx);
    } catch (err) {
      showToast(err.message, "error");
    } finally {
      setLoading(false);
    }
  });

  container.querySelector("#go-analysis-btn")?.addEventListener("click", () => {
    ctx.navigate("analysis");
  });
}

