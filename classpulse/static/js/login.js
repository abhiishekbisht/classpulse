import { api } from "./api.js";
import { escapeHtml, sanitizeReturnUrl, showToast } from "./ui.js";

const root = document.getElementById("cp-login-root");
const params = new URLSearchParams(window.location.search);
const returnUrl = sanitizeReturnUrl(params.get("next"));

let state = {
  user: null,
  evaluationMode: root?.dataset?.evalMode === "1",
  needsMfaSetup: false,
  needsMfaVerify: false,
  needsPasswordChange: false,
  mfaEnrollment: null,
  recoveryCodes: null,
  currentPassword: "",
  error: "",
};

async function init() {
  try {
    await api.ensureCsrf();
    const me = await api.me();
    applyPayload(me);
    if (me?.fully_authenticated) {
      window.location.replace(returnUrl);
      return;
    }
  } catch {
    // not signed in
  }
  await render();
}

function applyPayload(data) {
  state.user = data?.user || null;
  if (data?.evaluation_mode !== undefined) state.evaluationMode = Boolean(data.evaluation_mode);
  state.needsMfaSetup = state.evaluationMode ? false : Boolean(data?.needs_mfa_setup);
  state.needsMfaVerify = state.evaluationMode ? false : Boolean(data?.needs_mfa_verify);
  state.needsPasswordChange = state.evaluationMode ? false : Boolean(data?.needs_password_change);
}

async function render() {
  if (state.recoveryCodes) {
    root.innerHTML = `
      <div style="display:grid;gap:14px;">
        <div>
          <h1 style="margin:0 0 6px;font-size:1.125rem;">Save Recovery Codes</h1>
          <p style="margin:0;font-size:0.85rem;color:var(--muted);line-height:1.5;">
            Store these single-use recovery codes in a secure password manager. They will not be shown again.
          </p>
        </div>
        <div class="mono" style="display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:12px;background:var(--bg);border:1px solid var(--border);border-radius:8px;font-size:0.82rem;">
          ${state.recoveryCodes.map((c) => `<div>${escapeHtml(c)}</div>`).join("")}
        </div>
        <button type="button" id="cp-rec-continue" class="btn btn-primary">I have saved these codes — Continue</button>
      </div>
    `;
    document.getElementById("cp-rec-continue").addEventListener("click", () => {
      window.location.replace(returnUrl);
    });
    return;
  }

  if (state.user && state.needsPasswordChange) {
    root.innerHTML = `
      <form id="cp-pwchg-form" style="display:grid;gap:14px;">
        <div>
          <h1 style="margin:0 0 6px;font-size:1.125rem;">Update Temporary Password</h1>
          <p style="margin:0;font-size:0.85rem;color:var(--muted);">
            Signed in as <strong class="mono">${escapeHtml(state.user.admin_id)}</strong>. Choose a new password (15–128 characters).
          </p>
        </div>
        ${state.error ? `<div class="notice-banner notice-banner--error" role="alert"><span>${escapeHtml(state.error)}</span></div>` : ""}
        ${
          !state.currentPassword
            ? `<div class="form-field"><label for="chg-cur-pw">Current password</label><input id="chg-cur-pw" type="password" autocomplete="current-password" required /></div>`
            : ""
        }
        <div class="form-field"><label for="chg-new-pw">New password (min 15 characters)</label><input id="chg-new-pw" type="password" minlength="15" maxlength="128" autocomplete="new-password" required /></div>
        <div class="form-field"><label for="chg-conf-pw">Confirm new password</label><input id="chg-conf-pw" type="password" minlength="15" maxlength="128" autocomplete="new-password" required /></div>
        <div style="display:flex;gap:10px;justify-content:space-between;">
          <button type="button" id="cp-cancel-sess" class="btn btn-ghost">Sign out</button>
          <button type="submit" class="btn btn-primary">Save Password</button>
        </div>
      </form>
    `;
    document.getElementById("cp-cancel-sess").addEventListener("click", signOutReset);
    document.getElementById("cp-pwchg-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      state.error = "";
      const cur = state.currentPassword || document.getElementById("chg-cur-pw").value;
      const nxt = document.getElementById("chg-new-pw").value;
      const conf = document.getElementById("chg-conf-pw").value;
      if (nxt.length < 15 || nxt.length > 128) {
        state.error = "New password must be between 15 and 128 characters.";
        return render();
      }
      if (nxt !== conf) {
        state.error = "New password and confirmation do not match.";
        return render();
      }
      try {
        await api.changePassword(cur, nxt);
        state.currentPassword = "";
        const me = await api.me();
        applyPayload(me);
        showToast("Password updated.", "success");
        if (me?.fully_authenticated) {
          window.location.replace(returnUrl);
          return;
        }
        await render();
      } catch (err) {
        state.error = err?.message || "Failed to update password.";
        await render();
      }
    });
    return;
  }

  if (state.user && (state.needsMfaSetup || state.needsMfaVerify)) {
    if (state.needsMfaSetup && !state.mfaEnrollment) {
      try {
        state.mfaEnrollment = await api.mfaEnroll();
      } catch (err) {
        state.error = err?.message || "Unable to initialize MFA enrollment.";
      }
    }
    root.innerHTML = `
      <form id="cp-mfa-form" style="display:grid;gap:14px;">
        <div>
          <h1 style="margin:0 0 6px;font-size:1.125rem;">${state.needsMfaSetup ? "Set Up Two-Factor Authentication" : "Two-Factor Verification"}</h1>
          <p style="margin:0;font-size:0.85rem;color:var(--muted);line-height:1.45;">
            ${
              state.needsMfaSetup
                ? "Add this TOTP secret to your authenticator app, then enter the 6-digit code to finish setup."
                : `Enter the 6-digit code from your authenticator app or a recovery code for ${escapeHtml(state.user.admin_id)}.`
            }
          </p>
        </div>
        ${state.error ? `<div class="notice-banner notice-banner--error" role="alert"><span>${escapeHtml(state.error)}</span></div>` : ""}
        ${
          state.needsMfaSetup && state.mfaEnrollment
            ? `<div style="padding:12px;background:var(--bg);border:1px solid var(--border);border-radius:8px;display:grid;gap:6px;">
                <div style="font-size:0.75rem;color:var(--muted);">Authenticator Secret (Base32)</div>
                <div class="mono" style="font-size:0.88rem;word-break:break-all;">${escapeHtml(state.mfaEnrollment.secret)}</div>
                <div style="font-size:0.72rem;color:var(--muted);word-break:break-all;">URI: <span class="mono">${escapeHtml(state.mfaEnrollment.otpauth_uri)}</span></div>
              </div>`
            : ""
        }
        <div class="form-field">
          <label for="mfa-code-input">Authenticator or recovery code</label>
          <input id="mfa-code-input" type="text" inputmode="numeric" autocomplete="one-time-code" placeholder="123456" required />
        </div>
        <div style="display:flex;gap:10px;justify-content:space-between;">
          <button type="button" id="cp-cancel-sess" class="btn btn-ghost">Sign out</button>
          <button type="submit" class="btn btn-primary">Verify</button>
        </div>
      </form>
    `;
    document.getElementById("cp-cancel-sess").addEventListener("click", signOutReset);
    document.getElementById("cp-mfa-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      state.error = "";
      const code = document.getElementById("mfa-code-input").value.trim();
      if (!code) {
        state.error = "Enter the 6-digit authenticator code or a recovery code.";
        return render();
      }
      try {
        const res = await api.mfaVerify(code);
        applyPayload(res);
        if (Array.isArray(res.recovery_codes) && res.recovery_codes.length > 0) {
          state.recoveryCodes = res.recovery_codes;
          showToast("Two-factor authentication enabled.", "success");
          return render();
        }
        if (res.fully_authenticated) {
          showToast("Verification complete.", "success");
          window.location.replace(returnUrl);
          return;
        }
        await render();
      } catch (err) {
        state.error = err?.message || "Verification failed.";
        await render();
      }
    });
    return;
  }

  root.innerHTML = `
    <form id="cp-login-form" style="display:grid;gap:14px;">
      <div>
        ${state.evaluationMode ? `<span class="badge badge-accent" style="margin-bottom:8px;">Local Evaluation Environment</span>` : ""}
        <h1 style="margin:0 0 4px;font-size:1.15rem;">Sign in</h1>
        <p style="margin:0;font-size:0.85rem;color:var(--muted);">Classroom intelligence &amp; punctuality monitoring.</p>
      </div>
      ${state.error ? `<div class="notice-banner notice-banner--error" role="alert"><span>${escapeHtml(state.error)}</span></div>` : ""}
      <div class="form-field">
        <label for="login-admin-id">Administrator ID</label>
        <input id="login-admin-id" name="admin_id" type="text" autocomplete="username" placeholder="${state.evaluationMode ? "admin or superadmin" : "e.g. superadmin"}" required />
      </div>
      <div class="form-field">
        <label for="login-password">Password</label>
        <div style="position:relative;display:flex;align-items:center;">
          <input id="login-password" name="password" type="password" autocomplete="current-password" style="padding-right:54px;width:100%;" required />
          <button type="button" id="cp-toggle-pw" class="btn-icon" aria-label="Show password" style="position:absolute;right:8px;font-size:0.75rem;">Show</button>
        </div>
      </div>
      <button type="submit" class="btn btn-primary" id="cp-login-submit" style="width:100%;">Sign in</button>
    </form>
    ${state.evaluationMode ? `
      <div id="cp-eval-creds" style="margin-top:16px;padding:12px;background:var(--bg-inset);border:1px solid var(--border);border-radius:var(--radius-md);display:grid;gap:10px;font-size:0.82rem;">
        <div style="font-weight:600;color:var(--text);">Evaluation Access Credentials</div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div><strong>Administrator:</strong> <span class="mono">admin</span> / <span class="mono">admin123</span></div>
          <button type="button" class="btn btn-xs btn-ghost" data-fill-user="admin" data-fill-pw="admin123">Fill</button>
        </div>
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
          <div><strong>Super Admin:</strong> <span class="mono">superadmin</span> / <span class="mono">superadmin123</span></div>
          <button type="button" class="btn btn-xs btn-ghost" data-fill-user="superadmin" data-fill-pw="superadmin123">Fill</button>
        </div>
      </div>
    ` : ""}
  `;

  root.querySelectorAll("[data-fill-user]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById("login-admin-id").value = btn.dataset.fillUser || "";
      document.getElementById("login-password").value = btn.dataset.fillPw || "";
      document.getElementById("login-admin-id").focus();
    });
  });

  const pwInput = document.getElementById("login-password");
  const toggleBtn = document.getElementById("cp-toggle-pw");
  toggleBtn.addEventListener("click", () => {
    const showing = pwInput.type === "text";
    pwInput.type = showing ? "password" : "text";
    toggleBtn.textContent = showing ? "Show" : "Hide";
    toggleBtn.setAttribute("aria-label", showing ? "Show password" : "Hide password");
  });

  document.getElementById("cp-login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    state.error = "";
    const adminId = document.getElementById("login-admin-id").value.trim();
    const password = pwInput.value;
    if (!adminId || !password) {
      state.error = "Administrator ID and password are required.";
      return render();
    }
    const btn = document.getElementById("cp-login-submit");
    btn.disabled = true;
    btn.textContent = "Signing in…";
    try {
      await api.ensureCsrf();
      const res = await api.login(adminId, password);
      state.currentPassword = password;
      applyPayload(res);
      if (res.fully_authenticated) {
        showToast("Signed in to ClassPulse.", "success");
        window.location.replace(returnUrl);
        return;
      }
      await render();
    } catch (err) {
      state.error = err?.message || "Sign-in failed.";
      await render();
    }
  });
}

async function signOutReset() {
  try {
    await api.logout();
  } catch {
    // ignore
  }
  state = {
    user: null,
    needsMfaSetup: false,
    needsMfaVerify: false,
    needsPasswordChange: false,
    mfaEnrollment: null,
    recoveryCodes: null,
    currentPassword: "",
    error: "",
  };
  await render();
}

init();
