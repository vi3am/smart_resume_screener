import { useEffect, useRef, useState } from "react";
import { fetchAuthConfig } from "../../api/authApi.js";
import Button from "../ui/Button.jsx";

const GOOGLE_GSI_SRC = "https://accounts.google.com/gsi/client";

function generateOAuthState() {
  const bytes = new Uint8Array(16);
  window.crypto.getRandomValues(bytes);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

let cachedConfigPromise = null;
let gsiScriptPromise = null;

function loadAuthConfig() {
  if (!cachedConfigPromise) {
    cachedConfigPromise = fetchAuthConfig().catch((error) => {
      cachedConfigPromise = null;
      throw error;
    });
  }
  return cachedConfigPromise;
}

function ensureGoogleIdentityScript() {
  if (typeof window === "undefined") {
    return Promise.reject(new Error("Browser environment required"));
  }
  if (window.google?.accounts?.oauth2?.initCodeClient) {
    return Promise.resolve();
  }
  if (gsiScriptPromise) {
    return gsiScriptPromise;
  }

  gsiScriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${GOOGLE_GSI_SRC}"]`);
    if (existing) {
      if (existing.dataset.loadFailed === "true") {
        existing.remove();
      } else if (window.google?.accounts?.oauth2?.initCodeClient) {
        resolve();
        return;
      } else {
        existing.addEventListener("load", () => resolve(), { once: true });
        existing.addEventListener(
          "error",
          () => {
            existing.dataset.loadFailed = "true";
            existing.remove();
            gsiScriptPromise = null;
            reject(new Error("Failed to load Google Sign-In script"));
          },
          { once: true },
        );
        return;
      }
    }

    const script = document.createElement("script");
    script.src = GOOGLE_GSI_SRC;
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => {
      script.dataset.loadFailed = "true";
      script.remove();
      gsiScriptPromise = null;
      reject(new Error("Failed to load Google Sign-In script"));
    };
    document.head.appendChild(script);
  });

  return gsiScriptPromise;
}

function GoogleGlyph() {
  return (
    <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
      />
      <path
        fill="#FBBC05"
        d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
      />
    </svg>
  );
}

export default function GoogleAuthButton({
  label = "Continue with Google",
  disabled = false,
  onSuccessCode,
  onError,
}) {
  const [config, setConfig] = useState({
    loading: true,
    googleEnabled: false,
    clientId: null,
  });
  const [launchingPopup, setLaunchingPopup] = useState(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    let cancelled = false;

    loadAuthConfig()
      .then((data) => {
        if (cancelled) return;
        const enabled = Boolean(data?.google_enabled && data?.google_client_id);
        setConfig({
          loading: false,
          googleEnabled: enabled,
          clientId: enabled ? data.google_client_id : null,
        });
        if (enabled) {
          void ensureGoogleIdentityScript().catch(() => {});
        }
      })
      .catch(() => {
        if (cancelled) return;
        setConfig({
          loading: false,
          googleEnabled: false,
          clientId: null,
        });
      });

    return () => {
      cancelled = true;
      mountedRef.current = false;
    };
  }, []);

  async function handleGoogleClick() {
    if (!config.googleEnabled || !config.clientId || disabled || launchingPopup) {
      return;
    }

    setLaunchingPopup(true);
    try {
      await ensureGoogleIdentityScript();
      const initCodeClient = window.google?.accounts?.oauth2?.initCodeClient;
      if (typeof initCodeClient !== "function") {
        throw new Error("Google Sign-In client is unavailable.");
      }

      const expectedState = generateOAuthState();
      const codeClient = initCodeClient({
        client_id: config.clientId,
        scope: "openid email profile",
        ux_mode: "popup",
        state: expectedState,
        callback: (response) => {
          if (mountedRef.current) {
            setLaunchingPopup(false);
          }
          if (response?.error) {
            onError?.(
              response.error_description || "Google authentication was cancelled or failed.",
            );
            return;
          }
          if (response?.state !== expectedState) {
            onError?.("Google authentication state mismatch. Please try again.");
            return;
          }
          if (!response?.code) {
            onError?.("Google did not return an authorization code.");
            return;
          }
          onSuccessCode?.(response.code);
        },
        error_callback: (err) => {
          if (mountedRef.current) {
            setLaunchingPopup(false);
          }
          if (err?.type === "popup_closed") {
            onError?.("Google sign-in popup was closed before finishing.");
          } else {
            onError?.("Unable to open Google sign-in popup. Allow popups and try again.");
          }
        },
      });

      codeClient.requestCode();
    } catch (error) {
      if (mountedRef.current) {
        setLaunchingPopup(false);
      }
      onError?.(error?.message || "Unable to start Google sign-in.");
    }
  }

  const isDisabled = disabled || config.loading || !config.googleEnabled;

  return (
    <div className="space-y-1.5">
      <Button
        type="button"
        variant="secondary"
        size="lg"
        disabled={isDisabled}
        loading={launchingPopup}
        loadingLabel="Connecting to Google..."
        onClick={handleGoogleClick}
        className="w-full min-h-11 rounded-full! border-line-strong! bg-surface! hover:bg-surface-subtle! text-ink! font-medium text-[13.5px] shadow-none!"
      >
        <GoogleGlyph />
        <span>{label}</span>
      </Button>
      {!config.loading && !config.googleEnabled && (
        <p className="text-[11px] text-center text-ink-muted leading-snug">
          Google sign-in is not configured in this environment.
        </p>
      )}
    </div>
  );
}
