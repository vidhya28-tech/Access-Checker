
/**
 * Authentication pages: Sign In, Create Account, Forgot/Reset Password.
 */

document.addEventListener("DOMContentLoaded", async () => {
  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const forgotForm = document.getElementById("forgot-form");
  const resetForm = document.getElementById("reset-form");
    const resetTokenInput = document.getElementById("reset-token");

  if (resetTokenInput) {
    const token = new URLSearchParams(window.location.search).get("token");

    if (token) {
      resetTokenInput.value = token;
      resetTokenInput.readOnly = true;
      resetTokenInput.closest(".form-group").style.display = "none";
      resetForm.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  // SIGN IN
  if (loginForm) {
    const feedback = document.getElementById("login-feedback");
    const emailInput = document.getElementById("login-email");
    const passwordInput = document.getElementById("login-password");

    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      feedback.textContent = "";

      const email = emailInput.value.trim().toLowerCase();
      const password = passwordInput.value;

      if (!email || !password) {
        feedback.textContent = "Please enter your email and password.";
        return;
      }

      const submitButton = loginForm.querySelector('[type="submit"]');

      if (submitButton) submitButton.disabled = true;

      try {
        const res = await AccessAPI.request("/api/auth/login", {
          method: "POST",
          body: {
            email: email,
            password: password
          }
        });

        if (!res.user || !res.user.role) {
          throw new Error("Invalid login response from server.");
        }

        if (res.user.role === "admin") {
          window.location.href = "/pages/admin-dashboard.html";
        } else if (res.user.role === "institution") {
          window.location.href = "/pages/institution-dashboard.html";
        } else {
          window.location.href = "/pages/user-dashboard.html";
        }

      } catch (err) {
        feedback.textContent = err.message || "Login failed. Please try again.";
        console.error("Login request failed:", err.status, err.payload);
      } finally {
        if (submitButton) submitButton.disabled = false;
      }
    });
  }

  // REGISTER
  if (registerForm) {
    const roleSel = document.getElementById("reg-role");
    const instFields = document.getElementById("institution-fields");
    const stateSel = document.getElementById("reg-inst-state");
    const feedback = document.getElementById("register-feedback");

    roleSel.addEventListener("change", () => {
      instFields.hidden = roleSel.value !== "institution";
    });

    try {
      const stRes = await AccessAPI.request("/api/locations/states");

      (stRes.states || []).forEach((st) => {
        const opt = document.createElement("option");
        opt.value = st;
        opt.textContent = st;
        stateSel.appendChild(opt);
      });
    } catch (err) {
      console.warn("Could not load states:", err);
    }

    registerForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      feedback.textContent = "";

      const pw = document.getElementById("reg-password").value;
      const confirmEl = document.getElementById("reg-confirm-password");
      const confirmPw = confirmEl ? confirmEl.value : pw;

      if (pw !== confirmPw) {
        feedback.textContent = "Password and confirm password do not match.";
        return;
      }

      const body = {
        full_name: document.getElementById("reg-name").value.trim(),
        email: document.getElementById("reg-email").value.trim().toLowerCase(),
        password: pw,
        confirm_password: confirmPw,
        role: roleSel.value
      };

      if (roleSel.value === "institution") {
        body.organization_name = document.getElementById("reg-org-name").value.trim();
        body.institution_type = document.getElementById("reg-inst-type").value.trim();
        body.registration_number = document.getElementById("reg-reg-no").value.trim();
        body.city = document.getElementById("reg-inst-city").value.trim();
        body.state = stateSel.value;
      }

      try {
        const res = await AccessAPI.request("/api/auth/register", {
          method: "POST",
          body
        });

        feedback.textContent = res.message || "Registration successful.";
        registerForm.reset();
        instFields.hidden = true;

      } catch (err) {
        feedback.textContent = err.message;
      }
    });
  }

  // FORGOT PASSWORD
  if (forgotForm) {
    const feedback = document.getElementById("forgot-feedback");
    const params = new URLSearchParams(window.location.search);

    if (params.get("token")) {
      document.getElementById("reset-token").value = params.get("token");
    }

    forgotForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      feedback.textContent = "";

      try {
        const res = await AccessAPI.request("/api/auth/forgot-password", {
          method: "POST",
          body: {
            email: document.getElementById("forgot-email").value.trim().toLowerCase()
          }
        });

        feedback.textContent = res.message;

      } catch (err) {
        feedback.textContent = err.message;
      }
    });
  }

  // RESET PASSWORD
  if (resetForm) {
    const feedback = document.getElementById("reset-feedback");

    resetForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      feedback.textContent = "";

      try {
        const res = await AccessAPI.request("/api/auth/reset-password", {
          method: "POST",
          body: {
            token: document.getElementById("reset-token").value.trim(),
            new_password: document.getElementById("reset-password").value
          }
        });

        feedback.textContent = res.message;
        resetForm.reset();

      } catch (err) {
        feedback.textContent = err.message;
      }
    });
  }
});
