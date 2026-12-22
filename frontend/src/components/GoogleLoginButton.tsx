"use client";

import type { ApiError } from "@/lib/errors";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { authAPI } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { useTranslation } from "react-i18next";
import toast from "react-hot-toast";
import { Loader2, CheckCircle } from "lucide-react";
import { getStoredSource, clearStoredSource } from "@/lib/sourceTracking";

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (config: any) => void;
          renderButton: (element: HTMLElement, config: any) => void;
        };
      };
    };
  }
}

interface GoogleLoginButtonProps {
  onSuccess?: (user: any) => void;
  portal?: "jobon" | "ijp";  // "ijp" = Student meldet sich aus dem IJP-Flow an
}

export default function GoogleLoginButton({ onSuccess, portal }: GoogleLoginButtonProps) {
  const [googleConfig, setGoogleConfig] = useState<{ enabled: boolean; client_id?: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState(false);
  const [consent, setConsent] = useState(false);
  const [needsConsent, setNeedsConsent] = useState(false);     // erst nach erkannter Neu-Registrierung
  const [pendingCredential, setPendingCredential] = useState<string | null>(null);
  const { setAuth } = useAuth();
  const { t } = useTranslation();
  const router = useRouter();
  const buttonRef = useRef<HTMLDivElement>(null);
  const renderedRef = useRef(false);

  const loadGoogleConfig = async () => {
    try {
      const response = await authAPI.getGoogleConfig();
      setGoogleConfig(response.data);
    } catch {
      setGoogleConfig({ enabled: false });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    // 1) GSI-Script SOFORT laden (parallel zur Config) -> Button erscheint schneller
    if (typeof document !== "undefined" && !document.getElementById("google-gsi-script")) {
      const s = document.createElement("script");
      s.id = "google-gsi-script";
      s.src = "https://accounts.google.com/gsi/client";
      s.async = true;
      s.defer = true;
      document.body.appendChild(s);
    }
    // 2) Client-ID bevorzugt aus Env (kein Backend-Roundtrip), sonst per API
    const envClientId = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID;
    if (envClientId) {
      setGoogleConfig({ enabled: true, client_id: envClientId });
      setLoading(false);
    } else {
      loadGoogleConfig();
    }
  }, []);

  const submitGoogle = async (credential: string, accepted: boolean) => {
    setProcessing(true);
    try {
      // Quelle robust ermitteln: zuerst direkt aus der aktuellen URL (?source=…),
      // sonst aus dem localStorage (falls vorher herumgeklickt wurde).
      const urlSource = typeof window !== "undefined"
        ? new URLSearchParams(window.location.search).get("source")
        : null;
      const sourceToken = urlSource || getStoredSource();
      const result = await authAPI.googleLogin(credential, accepted, sourceToken, portal || null);
      const { access_token, user, is_new_user } = result.data;

      localStorage.setItem("token", access_token);
      localStorage.setItem("user", JSON.stringify(user));
      clearStoredSource();  // Quelle wurde verwendet
      setAuth(access_token, user);
      setNeedsConsent(false);
      setPendingCredential(null);

      if (user.role === "company") {
        toast.success(t("auth.loginSuccess"));
        router.push("/company/dashboard");
      } else if (user.role === "admin") {
        toast.success(t("auth.loginSuccess"));
        router.push("/admin/dashboard");
      } else if (is_new_user) {
        toast.success(t("auth.accountCreated"));
        router.push("/applicant/profile");
      } else {
        toast.success(t("auth.loginSuccess"));
        router.push("/applicant/applications");
      }

      if (onSuccess) onSuccess(user);
    } catch (err) {
      const error = err as ApiError;
      const status = error.response?.status;
      const detail = error.response?.data?.detail;
      const detailStr = typeof detail === "string" ? detail : "";
      const isPrivacy =
        detail === "privacy_required" ||
        (status === 400 && (detailStr.toLowerCase().includes("datenschutz") || detailStr.toLowerCase().includes("privacy")));
      if (isPrivacy) {
        // Neuer Nutzer: Datenschutz-Zustimmung jetzt einblenden, Credential merken
        setPendingCredential(credential);
        setNeedsConsent(true);
      } else {
        toast.error(detailStr || t("auth.googleLoginFailed"));
      }
    } finally {
      setProcessing(false);
    }
  };

  const handleGoogleResponse = async (response: { credential?: string }) => {
    if (!response.credential) {
      toast.error(t("auth.googleLoginFailed"));
      return;
    }
    await submitGoogle(response.credential, false);
  };

  // E-Mail aus dem Google-Credential (JWT) lesen, um sie in der Consent-Box anzuzeigen.
  const googleEmail = useMemo(() => {
    if (!pendingCredential) return null;
    try {
      const part = pendingCredential.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      const payload = JSON.parse(decodeURIComponent(escape(atob(part))));
      return typeof payload.email === "string" ? payload.email : null;
    } catch {
      return null;
    }
  }, [pendingCredential]);

  // Zurück vom Datenschutz-Schritt zum Google-Button (Nutzer bricht ab).
  // renderedRef zurücksetzen und Button neu rendern, da das Button-Div neu gemountet wird.
  const handleCancelConsent = () => {
    setNeedsConsent(false);
    setPendingCredential(null);
    setConsent(false);
    renderedRef.current = false;
    requestAnimationFrame(() => requestAnimationFrame(renderGoogleButton));
  };

  const renderGoogleButton = () => {
    if (renderedRef.current || !window.google || !googleConfig?.client_id || !buttonRef.current) return;

    window.google.accounts.id.initialize({
      client_id: googleConfig.client_id,
      callback: handleGoogleResponse,
      auto_select: false,
      cancel_on_tap_outside: true,
    });

    // Breite nach Layout-Tick messen; wenn DOM noch nicht final (Breite 0), erneut versuchen
    let attempts = 0;
    const measure = () => {
      if (!buttonRef.current || !window.google) return;
      const containerWidth = Math.floor(buttonRef.current.getBoundingClientRect().width);
      if (containerWidth < 100 && attempts < 20) {
        attempts++;
        requestAnimationFrame(measure);
        return;
      }
      // Google erlaubt 200–400px. Auf die echte Card-Innenbreite begrenzen:
      // Seite hat px-4 (32px) + Card p-6 (48px) = 80px horizontales Padding.
      // Sonst ragt der (breitere) personalisierte "Als … fortfahren"-Button rechts raus.
      const viewport = typeof window !== "undefined" ? window.innerWidth : 360;
      const width = Math.max(200, Math.min(400, (containerWidth || 360) - 8, viewport - 88));
      buttonRef.current.innerHTML = "";
      window.google.accounts.id.renderButton(buttonRef.current, {
        theme: "outline",
        size: "large",
        width,
        text: "continue_with",
        locale: "de",
        shape: "rectangular",
      });
      renderedRef.current = true;
    };

    // Zwei Frames warten damit das Layout stabil ist (nur EINMAL rendern – kein
    // Neu-Rendern bei Resize, das sonst zu falschen Breiten/abgeschnittenem Rand führt)
    requestAnimationFrame(() => requestAnimationFrame(measure));
  };

  const initGoogle = () => {
    if (document.getElementById("google-gsi-script")) {
      if (window.google) {
        renderGoogleButton();
      } else {
        const interval = setInterval(() => {
          if (window.google) {
            clearInterval(interval);
            renderGoogleButton();
          }
        }, 100);
      }
      return;
    }

    const script = document.createElement("script");
    script.id = "google-gsi-script";
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.defer = true;
    script.onload = renderGoogleButton;
    document.body.appendChild(script);
  };

  useEffect(() => {
    if (googleConfig?.enabled && googleConfig?.client_id) {
      initGoogle();
    }
  }, [googleConfig]);

  if (loading) {
    return (
      <div className="flex justify-center py-3">
        <Loader2 className="h-5 w-5 animate-spin text-gray-400" />
      </div>
    );
  }

  if (!googleConfig?.enabled) return null;

  return (
    <div className="w-full flex flex-col items-center gap-3">
      {/* GSI-Button IMMER gemountet lassen – nur ausblenden. Sonst wird auf Safari das
          GSI-iframe mitten im Credential-Rückfluss zerstört -> weiße Seite (siehe f687cb0). */}
      <div
        key="gsi-button"
        ref={buttonRef}
        className="w-full max-w-[400px] justify-center"
        style={{ minHeight: "44px", display: processing || needsConsent ? "none" : "flex" }}
      />

      {processing && (
        <div key="gsi-processing" className="flex items-center justify-center gap-2 py-3 px-4 border border-gray-300 rounded-lg bg-gray-50 w-full max-w-[400px]">
          <Loader2 className="h-5 w-5 animate-spin text-gray-600" />
          <span className="text-gray-600">{t("auth.signingIn")}</span>
        </div>
      )}

      {needsConsent && (
        /* Neuer Nutzer erkannt -> jetzt Datenschutz-Zustimmung einblenden */
        <div key="gsi-consent" className="w-full max-w-[400px] flex flex-col gap-4 p-5 rounded-xl border border-primary-200 bg-primary-50/60 shadow-sm">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-full bg-primary-100 shrink-0">
              <CheckCircle className="h-5 w-5 text-primary-600" />
            </div>
            <div className="min-w-0">
              <p className="font-semibold text-gray-900 leading-tight">{t("auth.googleAlmostDone")}</p>
              {googleEmail && (
                <p className="text-xs text-gray-600 leading-snug mt-0.5 truncate">
                  {t("auth.googleSignedInAs")} <span className="font-medium">{googleEmail}</span>
                </p>
              )}
              <p className="text-xs text-gray-500 leading-snug mt-0.5">{t("auth.googleNeedsConsent")}</p>
            </div>
          </div>
          <label className="flex items-start gap-2 text-sm text-gray-700 cursor-pointer">
            <input
              type="checkbox"
              checked={consent}
              onChange={(e) => setConsent(e.target.checked)}
              className="mt-0.5 h-4 w-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500 shrink-0"
            />
            <span>
              {t("auth.privacyText")}{" "}
              <Link href="/datenschutz" target="_blank" className="text-primary-600 hover:underline">
                {t("auth.privacyLink")}
              </Link>{" "}
              {t("auth.privacyText2")}
            </span>
          </label>
          <button
            type="button"
            disabled={!consent || !pendingCredential}
            onClick={() => pendingCredential && submitGoogle(pendingCredential, true)}
            className="btn-primary w-full disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {t("auth.createAccount")}
          </button>
          <button
            type="button"
            onClick={handleCancelConsent}
            className="text-xs text-gray-500 hover:text-gray-700 underline self-center"
          >
            {t("auth.cancel")}
          </button>
        </div>
      )}
    </div>
  );
}
