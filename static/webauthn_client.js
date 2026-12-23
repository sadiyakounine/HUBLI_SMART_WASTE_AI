// ==============================================================================
// Hubli Smart Waste AI — Frontend WebAuthn / Passkey Client Module
// Supports User & Administrator Biometric Registration, Login, Step-Up & Revocation
// Security: Never touches biometric templates; sends only signed public-key responses
// ==============================================================================

(function (global) {
  "use strict";

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function base64UrlToUint8Array(base64Url) {
    const padding = "=".repeat((4 - (base64Url.length % 4)) % 4);
    const base64 = (base64Url + padding).replace(/-/g, "+").replace(/_/g, "/");
    const rawData = atob(base64);
    const output = new Uint8Array(rawData.length);
    for (let i = 0; i < rawData.length; i += 1) {
      output[i] = rawData.charCodeAt(i);
    }
    return output;
  }

  function bufferToBase64Url(buffer) {
    const bytes = new Uint8Array(buffer);
    let binary = "";
    for (let i = 0; i < bytes.byteLength; i += 1) {
      binary += String.fromCharCode(bytes[i]);
    }
    return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  function setStatus(el, text, isError) {
    if (!el) return;
    el.style.display = "block";
    el.textContent = text;
    el.style.padding = "10px 12px";
    el.style.borderRadius = "8px";
    el.style.fontSize = "12px";
    el.style.fontWeight = "600";
    if (isError) {
      el.style.background = "#fef2f2";
      el.style.color = "#991b1b";
      el.style.border = "1px solid #fecaca";
    } else {
      el.style.background = "#f0fdf4";
      el.style.color = "#166534";
      el.style.border = "1px solid #bbf7d0";
    }
  }

  async function apiPostJson(url, bodyObj) {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": getCsrfToken(),
      },
      credentials: "same-origin",
      body: JSON.stringify(bodyObj || {}),
    });
    let data = {};
    try {
      data = await res.json();
    } catch (_err) {
      data = { message: "Unexpected non-JSON server response (HTTP " + res.status + ")." };
    }
    if (!res.ok) {
      const msg = data.message || data.error || ("Request failed with status " + res.status);
      throw new Error(msg);
    }
    return data;
  }

  async function checkBrowserCapability(bannerId) {
    const el = document.getElementById(bannerId);
    if (!el) return;

    if (!global.isSecureContext) {
      setStatus(
        el,
        "WebAuthn requires HTTPS or http://localhost. Current origin is not a secure context; please use password fallback or open over HTTPS / localhost.",
        true
      );
      return;
    }
    if (global.location && global.location.hostname === "127.0.0.1") {
      setStatus(
        el,
        "Browser security note: 127.0.0.1 is an IP literal and browsers block WebAuthn RP ID binding on IP addresses. Open http://localhost:5000 (or HTTPS domain) to use Windows Hello / Passkeys.",
        true
      );
      return;
    }
    if (!global.PublicKeyCredential) {
      setStatus(
        el,
        "This browser does not support WebAuthn / Passkeys. Username and password sign-in remains active below.",
        true
      );
      return;
    }

    try {
      if (typeof PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable === "function") {
        const uvpa = await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable();
        if (uvpa) {
          setStatus(
            el,
            "Platform biometric authenticator detected (e.g., Windows Hello / device passkey ready).",
            false
          );
        } else {
          setStatus(
            el,
            "No local platform biometric authenticator reported as active. External/cross-device FIDO2 passkeys or username/password login remain available.",
            false
          );
        }
      }
    } catch (_err) {
      setStatus(el, "WebAuthn API available; capability query inconclusive. Password login remains ready.", false);
    }
  }

  async function startPasskeyLogin(opts) {
    const usernameEl = document.getElementById(opts.usernameInputId);
    const scopeEl = opts.scopeSelectId ? document.getElementById(opts.scopeSelectId) : null;
    const statusEl = document.getElementById(opts.statusBoxId);

    const username = usernameEl ? usernameEl.value.trim() : "";
    const loginScope = scopeEl ? scopeEl.value : "standard";

    if (!username) {
      setStatus(statusEl, "Enter your username before clicking Biometric / Passkey Sign In.", true);
      if (usernameEl) usernameEl.focus();
      return;
    }
    if (!global.PublicKeyCredential || !navigator.credentials) {
      setStatus(statusEl, "WebAuthn is not supported in this browser. Please sign in with your password.", true);
      return;
    }

    try {
      setStatus(statusEl, "Requesting authentication challenge...", false);
      const initData = await apiPostJson("/api/webauthn/login/options", {
        username: username,
        login_scope: loginScope,
      });

      const pubKeyOpts = JSON.parse(initData.publicKey);
      pubKeyOpts.challenge = base64UrlToUint8Array(pubKeyOpts.challenge);
      if (Array.isArray(pubKeyOpts.allowCredentials)) {
        pubKeyOpts.allowCredentials = pubKeyOpts.allowCredentials.map(function (c) {
          return Object.assign({}, c, { id: base64UrlToUint8Array(c.id) });
        });
      }

      setStatus(statusEl, "Waiting for device fingerprint / face / Windows Hello verification...", false);
      const assertion = await navigator.credentials.get({ publicKey: pubKeyOpts });
      if (!assertion) {
        throw new Error("No biometric assertion returned by authenticator.");
      }

      const credentialPayload = {
        id: assertion.id,
        rawId: bufferToBase64Url(assertion.rawId),
        type: assertion.type,
        authenticatorAttachment: assertion.authenticatorAttachment || null,
        response: {
          authenticatorData: bufferToBase64Url(assertion.response.authenticatorData),
          clientDataJSON: bufferToBase64Url(assertion.response.clientDataJSON),
          signature: bufferToBase64Url(assertion.response.signature),
          userHandle: assertion.response.userHandle
            ? bufferToBase64Url(assertion.response.userHandle)
            : null,
        },
      };

      const verifyRes = await apiPostJson("/api/webauthn/login/verify", {
        challenge_id: initData.challenge_id,
        login_scope: loginScope,
        credential: credentialPayload,
      });

      setStatus(
        statusEl,
        "Biometric authentication successful (" + verifyRes.user.role + "). Redirecting...",
        false
      );
      global.location.href = verifyRes.redirect_url || "/";
    } catch (err) {
      const passwordEl = opts.passwordInputId ? document.getElementById(opts.passwordInputId) : null;
      setStatus(
        statusEl,
        "Biometric sign-in failed: " + (err.message || err) + " You can use your username and password fallback above.",
        true
      );
      if (passwordEl) passwordEl.focus();
    }
  }

  async function confirmStepUpPassword(opts) {
    const pwEl = document.getElementById(opts.passwordInputId);
    const statusEl = document.getElementById(opts.statusBoxId);
    const password = pwEl ? pwEl.value : "";

    if (!password || !password.trim()) {
      setStatus(statusEl, "Enter your account password to unlock biometric enrollment.", true);
      if (pwEl) pwEl.focus();
      return;
    }

    try {
      setStatus(statusEl, "Verifying account password...", false);
      const res = await apiPostJson("/api/auth/step-up-password", { password: password });
      setStatus(
        statusEl,
        "Password verified (" + res.role + "). You may now register a biometric passkey for the next " + Math.floor(res.valid_for_seconds / 60) + " minutes.",
        false
      );
      if (pwEl) pwEl.value = "";
      setTimeout(function () {
        global.location.reload();
      }, 600);
    } catch (err) {
      setStatus(statusEl, "Password confirmation failed: " + (err.message || err), true);
    }
  }

  async function registerPasskeyDevice(opts) {
    const labelEl = document.getElementById(opts.labelInputId);
    const statusEl = document.getElementById(opts.statusBoxId);
    const label = labelEl ? labelEl.value.trim() : "";

    if (!global.PublicKeyCredential || !navigator.credentials) {
      setStatus(statusEl, "WebAuthn is not supported in this browser or origin.", true);
      return;
    }

    try {
      setStatus(statusEl, "Preparing WebAuthn registration challenge...", false);
      const initData = await apiPostJson("/api/webauthn/register/options", {});
      const pubKeyOpts = JSON.parse(initData.publicKey);
      pubKeyOpts.challenge = base64UrlToUint8Array(pubKeyOpts.challenge);
      pubKeyOpts.user.id = base64UrlToUint8Array(pubKeyOpts.user.id);
      if (Array.isArray(pubKeyOpts.excludeCredentials)) {
        pubKeyOpts.excludeCredentials = pubKeyOpts.excludeCredentials.map(function (c) {
          return Object.assign({}, c, { id: base64UrlToUint8Array(c.id) });
        });
      }

      setStatus(statusEl, "Complete fingerprint / face / Windows Hello prompt on your device...", false);
      const created = await navigator.credentials.create({ publicKey: pubKeyOpts });
      if (!created) {
        throw new Error("Authenticator creation canceled.");
      }

      const transports =
        typeof created.response.getTransports === "function"
          ? created.response.getTransports()
          : [];

      const credentialPayload = {
        id: created.id,
        rawId: bufferToBase64Url(created.rawId),
        type: created.type,
        authenticatorAttachment: created.authenticatorAttachment || null,
        response: {
          attestationObject: bufferToBase64Url(created.response.attestationObject),
          clientDataJSON: bufferToBase64Url(created.response.clientDataJSON),
          transports: transports,
        },
      };

      const res = await apiPostJson("/api/webauthn/register/verify", {
        challenge_id: initData.challenge_id,
        device_label: label || "Registered Passkey",
        credential: credentialPayload,
      });

      setStatus(
        statusEl,
        "Registered passkey '" + res.credential.device_label + "' (public key stored; no biometric data captured).",
        false
      );
      setTimeout(function () {
        global.location.reload();
      }, 700);
    } catch (err) {
      setStatus(statusEl, "Passkey registration failed: " + (err.message || err), true);
    }
  }

  async function manageCredential(action, credentialId, opts) {
    const statusEl = opts && opts.statusBoxId ? document.getElementById(opts.statusBoxId) : null;
    const isAdmin = Boolean(opts && opts.adminEndpoint);
    const prefix = isAdmin ? "/api/admin/webauthn/credentials/" : "/api/webauthn/credentials/";
    const endpoint = prefix + encodeURIComponent(credentialId) + "/" + action;
    let payload = {};
    if (action === "revoke") {
      const reason = global.prompt("Enter reason for revoking compromised passkey:", "Compromised or lost device");
      if (reason === null) return;
      payload = { reason: reason };
    }
    try {
      await apiPostJson(endpoint, payload);
      setStatus(statusEl, "Credential " + action + " completed.", false);
      setTimeout(function () {
        global.location.reload();
      }, 500);
    } catch (err) {
      setStatus(statusEl, "Failed to " + action + " credential: " + (err.message || err), true);
    }
  }

  global.HdmcWebAuthn = {
    checkBrowserCapability: checkBrowserCapability,
    startPasskeyLogin: startPasskeyLogin,
    confirmStepUpPassword: confirmStepUpPassword,
    registerPasskeyDevice: registerPasskeyDevice,
    revokePasskey: function (credId, opts) { return manageCredential("revoke", credId, opts); },
    removePasskey: function (credId, opts) { return manageCredential("remove", credId, opts); },
  };
})(window);
