
/**
 * API client and shared DOM/status helpers for Access-Checker.
 */

const AccessAPI = (() => {
  let csrfToken = null;
  let currentUser = null;
  let csrfPromise = null;

  async function ensureCsrf(forceRefresh = false) {
    if (forceRefresh) csrfToken = null;
    if (csrfToken) return csrfToken;

    if (!csrfPromise) {
      csrfPromise = (async () => {
        try {
          const res = await fetch("/api/auth/csrf", {
            method: "GET",
            credentials: "same-origin",
            cache: "no-store",
          });

          if (!res.ok) {
            throw new Error("Unable to obtain CSRF token. Please sign in again.");
          }

          const data = await res.json();
          if (!data.csrf_token) {
            throw new Error("CSRF token missing from server response.");
          }

          csrfToken = data.csrf_token;
          return csrfToken;
        } finally {
          csrfPromise = null;
        }
      })();
    }

    return csrfPromise;
  }

  async function getSession() {
    const res = await fetch("/api/auth/me", {
      credentials: "same-origin",
      cache: "no-store",
    });

    if (!res.ok) {
      currentUser = null;
      return { authenticated: false, user: null };
    }

    const data = await res.json();

    if (data.csrf_token) csrfToken = data.csrf_token;
    currentUser = data.user || null;

    return data;
  }

  async function request(url, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = { ...(options.headers || {}) };

    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      const token = await ensureCsrf();
      headers["X-CSRF-Token"] = token;
    }

    let body = options.body;

    if (
      body &&
      !(body instanceof FormData) &&
      typeof body === "object"
    ) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(body);
    }

    const res = await fetch(url, {
      ...options,
      method,
      headers,
      body,
      credentials: "same-origin",
    });

    const text = await res.text();
    let payload = {};

    try {
      payload = text ? JSON.parse(text) : {};
    } catch {
      payload = { error: text || "Unexpected server response." };
    }

    if (payload.csrf_token) {
      csrfToken = payload.csrf_token;
    }

    if (!res.ok) {
      const err = new Error(
        payload.message ||
        payload.error ||
        `Request failed (${res.status})`
      );

      err.status = res.status;
      err.payload = payload;

      // Refresh token after a CSRF rejection.
      if (
        res.status === 400 &&
        /csrf/i.test(err.message)
      ) {
        csrfToken = null;
      }

      throw err;
    }

    return payload;
  }

  function escapeHtml(str) {
    if (str === null || str === undefined) return "";

    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function statusBadgeHtml(status) {
    const norm = (status || "NOT VERIFIED").toUpperCase();

    if (norm === "AVAILABLE") {
      return '<span class="status-badge status-available" aria-label="Status: Available">&#10003; AVAILABLE</span>';
    }

    if (norm === "UNAVAILABLE") {
      return '<span class="status-badge status-unavailable" aria-label="Status: Unavailable">&#10007; UNAVAILABLE</span>';
    }

    return '<span class="status-badge status-not-verified" aria-label="Status: Not Verified">&#63; NOT VERIFIED</span>';
  }

  function originLabel(origin) {
    const map = {
      external_dataset: "External Place Discovery",
      community_submission: "Community Submission",
      institution_submission: "Institution Submission",
      admin_entry: "Admin Record",
    };

    return map[origin] || origin || "Public Record";
  }

  function getCachedUser() {
    return currentUser;
  }

  return {
    ensureCsrf,
    getSession,
    getCachedUser,
    request,
    escapeHtml,
    statusBadgeHtml,
    originLabel,
  };
})();
