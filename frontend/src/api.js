const API_BASE = "/api";
const AUTH_TOKEN_KEY = "devsandbox_auth_token";

export function getStoredToken() {
  return sessionStorage.getItem(AUTH_TOKEN_KEY) || "";
}

export function setStoredToken(token) {
  if (token) {
    sessionStorage.setItem(AUTH_TOKEN_KEY, token);
    localStorage.removeItem(AUTH_TOKEN_KEY);
  }
}

export function clearStoredToken() {
  sessionStorage.removeItem(AUTH_TOKEN_KEY);
  localStorage.removeItem(AUTH_TOKEN_KEY);
}

async function request(path, options = {}) {
  const token = getStoredToken();
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    if (res.status === 401 && token === getStoredToken() && path !== "/auth/login" && path !== "/auth/register") {
      clearStoredToken();
      window.dispatchEvent(new Event("devsandbox-auth-expired"));
    }
    throw new Error(data.detail || `请求失败 (${res.status})`);
  }
  return data;
}

export const api = {
  getStatus: () => request("/demo/status"),
  getSnapshots: () => request("/demo/snapshots"),

  // Auth
  login: (username, password) =>
    request("/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  register: (payload) =>
    request("/auth/register", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  me: () => request("/auth/me"),
  logout: () =>
    request("/auth/logout", {
      method: "POST",
    }),

  getLearningCatalog: () => request("/learning/catalog"),
  getLearningDashboard: () => request("/learning/dashboard"),
  saveLearningProfile: (payload) => request("/learning/profile", { method: "PUT", body: JSON.stringify(payload) }),
  submitDiagnostic: (answers) => request("/learning/diagnostic", { method: "POST", body: JSON.stringify({ answers }) }),
  saveLearningPlan: () => request("/learning/plan", { method: "POST" }),
  getEvidencePackage: (sessionId) => request(`/intern/sessions/${sessionId}/evidence-package`),

  // Enterprise
  getBaselines: () => request("/enterprise/baselines"),
  previewSanitize: (payload) =>
    request("/enterprise/norms/preview-sanitize", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  checkNormConflict: (payload) =>
    request("/enterprise/norms/check-conflict", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  createNorm: (payload) =>
    request("/enterprise/norms", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getMemoryOverview: () => request("/enterprise/memory/overview"),
  queryMemory: (payload) =>
    request("/enterprise/memory/query", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  previewSessionSop: (sessionId) =>
    request(`/enterprise/reports/${sessionId}/consolidate-sop/preview`, { method: "POST" }),
  consolidateSessionSop: (sessionId, decision = {}) =>
    request(`/enterprise/reports/${sessionId}/consolidate-sop`, {
      method: "POST",
      body: JSON.stringify(decision),
    }),
  getTasks: () => request("/enterprise/tasks"),
  createCustomLab: (payload) =>
    request("/enterprise/labs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  archiveCustomLab: (labId, archived = true) =>
    request(`/enterprise/labs/${labId}/archive`, {
      method: "POST",
      body: JSON.stringify({ archived }),
    }),
  createTask: (payload) =>
    request("/enterprise/tasks", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getReports: () => request("/enterprise/reports"),
  getReportDetail: (sessionId) => request(`/enterprise/reports/${sessionId}`),
  submitDecision: (sessionId, decision, note) =>
    request(`/enterprise/reports/${sessionId}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, note }),
    }),
  getRoiTelemetry: () => request("/enterprise/roi-telemetry"),

  // Intern
  getLabs: () => request("/intern/labs"),
  getTaskByCode: (inviteCode) =>
    request("/intern/tasks/join", { method: "POST", body: JSON.stringify({ invite_code: inviteCode }) }),
  getMySessions: () => request("/intern/sessions"),
  startSession: (taskId, internName) =>
    request("/intern/sessions", {
      method: "POST",
      body: JSON.stringify({ task_id: taskId, intern_name: internName }),
    }),
  getSession: (sessionId) => request(`/intern/sessions/${sessionId}`),
  sendChat: (sessionId, message) =>
    request(`/intern/sessions/${sessionId}/chat`, {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  requestHint: (sessionId, level, code) =>
    request(`/intern/sessions/${sessionId}/hint`, {
      method: "POST",
      body: JSON.stringify({ level, code }),
    }),
  submitCode: (sessionId, code, pasteEventsCount = 0, projectFiles = undefined) =>
    request(`/intern/sessions/${sessionId}/submit`, {
      method: "POST",
      body: JSON.stringify({ code, paste_events_count: pasteEventsCount, project_files: projectFiles }),
    }),
  submitStageDeliverable: (sessionId, stageName, content) =>
    request(`/intern/sessions/${sessionId}/stage-deliverable`, {
      method: "POST",
      body: JSON.stringify({ stage_name: stageName, content }),
    }),
  generateTargetedQA: (sessionId) =>
    request(`/intern/sessions/${sessionId}/targeted-qa/generate`, {
      method: "POST",
    }),
  submitTargetedQA: (sessionId, answers, pasteEventsCount = 0) =>
    request(`/intern/sessions/${sessionId}/targeted-qa/submit`, {
      method: "POST",
      body: JSON.stringify({ answers, paste_events_count: pasteEventsCount }),
    }),
};

