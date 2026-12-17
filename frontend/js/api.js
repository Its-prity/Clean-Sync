/**
 * Lightweight REST API client communicating with the FastAPI backend.
 */

const API_BASE = "/api";

async function request(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, options);

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const errData = await response.json();
      if (typeof errData.detail === "string") {
        message = errData.detail;
      } else if (Array.isArray(errData.detail) && errData.detail.length > 0) {
        message = errData.detail.map((d) => d.msg || JSON.stringify(d)).join("; ");
      }
    } catch {
      // Fallback to status text if error body is not JSON
    }
    throw new Error(message);
  }

  return response.json();
}

export const api = {
  getHealth: () => request("/health"),
  getSettings: () => request("/settings"),
  getDashboard: () => request("/dashboard"),
  listDatasets: () => request("/datasets"),
  getDataset: (id) => request(`/datasets/${id}`),
  deleteDataset: (id) => request(`/datasets/${id}`, { method: "DELETE" }),

  uploadCsv: (file) => {
    const formData = new FormData();
    formData.append("file", file);
    return request("/upload", { method: "POST", body: formData });
  },

  previewDataset: (id, limit = 20, useCleaned = false) =>
    request(`/datasets/${id}/preview?limit=${limit}&use_cleaned=${useCleaned}`),

  mapSchema: (id, mapping) =>
    request(`/datasets/${id}/map-schema`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mapping }),
    }),

  analyzeDataset: (id) =>
    request(`/datasets/${id}/analyze`, { method: "POST" }),

  cleanDataset: (id, options) =>
    request(`/datasets/${id}/clean`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(options),
    }),

  getReport: (id) => request(`/datasets/${id}/report`),

  exportUrl: (id, kind) => `${API_BASE}/datasets/${id}/export?kind=${encodeURIComponent(kind)}`,
};

