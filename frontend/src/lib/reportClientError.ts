// Meldet einen Frontend-Absturz (Fehlerseite) an das Backend, das ihn per
// Telegram weiterleitet. Best effort, wirft nie. Keine personenbezogenen Daten:
// nur Fehlermeldung, Pfad (Token/Query werden serverseitig entfernt), Browser.
const API_URL = process.env.NEXT_PUBLIC_API_URL || "https://ijp-portal.onrender.com/api/v1";

const sent = new Set<string>();

export function isPageTranslated(): boolean {
  try {
    const html = document.documentElement;
    return (
      html.classList.contains("translated-ltr") ||
      html.classList.contains("translated-rtl") ||
      !!document.querySelector("font[style*='vertical-align: inherit']")
    );
  } catch {
    return false;
  }
}

export function reportClientError(error: unknown, ref: string, kind: "page" | "global" = "page") {
  try {
    if (typeof window === "undefined") return;
    const message = (error instanceof Error ? error.message : String(error ?? "")).slice(0, 2000);
    const key = `${kind}:${message}`;
    if (sent.has(key)) return;
    sent.add(key);
    const body = JSON.stringify({
      message,
      ref,
      kind,
      url: window.location.href.slice(0, 1000),
      user_agent: navigator.userAgent.slice(0, 400),
      translated: isPageTranslated(),
      lang: (document.documentElement.lang || "").slice(0, 20),
    });
    fetch(`${API_URL}/client-errors`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      keepalive: true,
    }).catch(() => {});
  } catch {
    /* ignore */
  }
}
