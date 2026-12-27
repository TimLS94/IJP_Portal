#!/usr/bin/env python3
"""
JobOn / IJP – Autorisierter, NICHT-DESTRUKTIVER Security-Test ("Pentest-Agent").

Nur gegen Systeme einsetzen, die DIR gehören oder für die du eine schriftliche
Freigabe hast. Dieses Skript ist bewusst harmlos:
  - keine Brute-Force-Flut, kein DoS (nur einzelne, gedrosselte Requests)
  - keine persistenten Payloads (kein gespeichertes XSS/SQLi)
  - keine Daten werden verändert oder gelöscht
Es prüft Konfiguration & Zugriffskontrolle per GET/OPTIONS/HEAD.

Nutzung:
  python3 security_test.py --confirm \
      --frontend https://www.jobonportal.de \
      --backend  https://ijp-portal.onrender.com

Optional (für eingeloggte IDOR-/Objektzugriff-Checks, nur deine eigenen Test-Tokens):
      --applicant-token <JWT>   --other-doc-id 123
"""
import argparse
import sys
import time
import urllib.request
import urllib.error

OK, WARN, FAIL, INFO = "PASS", "WARN", "FAIL", "INFO"
_results = []


def log(level, name, detail=""):
    _results.append((level, name, detail))
    icon = {OK: "✅", WARN: "⚠️ ", FAIL: "🔴", INFO: "ℹ️ "}[level]
    print(f"{icon} [{level}] {name}" + (f" — {detail}" if detail else ""))


def req(url, method="GET", headers=None, timeout=20, data=None):
    """Einzelner, gedrosselter Request. Gibt (status, headers_dict, body_str) zurück."""
    time.sleep(0.4)  # Drosselung – kein Flooding
    body = data.encode() if isinstance(data, str) else data
    r = urllib.request.Request(url, method=method, headers=headers or {}, data=body)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            body = resp.read(4096).decode("utf-8", "ignore")
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, body
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in (e.headers or {}).items()}, ""
    except Exception as e:
        return None, {}, str(e)


def check_security_headers(frontend):
    status, h, _ = req(frontend + "/")
    if status is None:
        log(FAIL, "Frontend erreichbar", h.get("", ""))
        return
    expected = {
        "content-security-policy": "CSP fehlt (Schutz vor XSS/Injection)",
        "x-frame-options": "X-Frame-Options fehlt (Clickjacking möglich) – alternativ CSP frame-ancestors",
        "x-content-type-options": "X-Content-Type-Options: nosniff fehlt (MIME-Sniffing)",
        "referrer-policy": "Referrer-Policy fehlt (Referer-Leak)",
        "permissions-policy": "Permissions-Policy fehlt (Kamera/Mikro/Geo nicht eingeschränkt)",
    }
    for key, msg in expected.items():
        (log(OK, f"Header {key}", h[key][:60]) if key in h else log(WARN, f"Header {key}", msg))
    if "strict-transport-security" in h:
        log(OK, "Header strict-transport-security", h["strict-transport-security"][:60])
    else:
        log(WARN, "Header strict-transport-security", "HSTS fehlt")
    if "x-powered-by" in h or "x-aspnet-version" in h:
        log(WARN, "Tech-Leak", "x-powered-by Header verrät Technologie")
    else:
        log(OK, "Tech-Leak", "kein x-powered-by")


def check_docs_exposed(backend):
    for p in ("/docs", "/redoc", "/openapi.json"):
        status, _, _ = req(backend + p)
        (log(OK, f"API-Docs {p}", "nicht exponiert (404)") if status == 404
         else log(WARN, f"API-Docs {p}", f"erreichbar (HTTP {status}) – in Prod deaktivieren"))


def check_auth_enforced(backend):
    protected = [
        "/api/v1/admin/settings", "/api/v1/admin/users", "/api/v1/admin/companies/list",
        "/api/v1/applicants/me", "/api/v1/companies/me", "/api/v1/documents",
        "/api/v1/notifications",
    ]
    for p in protected:
        status, _, _ = req(backend + p)
        (log(OK, f"Auth {p}", f"HTTP {status}") if status in (401, 403)
         else log(FAIL, f"Auth {p}", f"HTTP {status} ohne Token – prüfen!"))


def check_cors(backend):
    status, h, _ = req(
        backend + "/api/v1/jobs/public", method="OPTIONS",
        headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "GET"},
    )
    acao = h.get("access-control-allow-origin")
    if acao in (None, ""):
        log(OK, "CORS Fremd-Origin", "kein Allow-Origin für evil.example.com")
    elif acao == "*":
        log(WARN, "CORS Fremd-Origin", "'*' – mit Credentials gefährlich")
    elif "evil.example.com" in acao:
        log(FAIL, "CORS Fremd-Origin", "fremder Origin wird reflektiert!")
    else:
        log(OK, "CORS Fremd-Origin", f"Allow-Origin={acao}")


def check_sensitive_paths(backend, frontend):
    for base, paths in ((backend, ["/.env", "/api/v1/.env", "/.git/config"]),
                        (frontend, ["/.env", "/.git/config", "/server-status"])):
        for p in paths:
            status, _, _ = req(base + p)
            (log(WARN, f"Pfad {p}", f"erreichbar (HTTP {status})") if status == 200
             else log(OK, f"Pfad {p}", f"nicht erreichbar ({status})"))


def check_rate_limit(backend):
    """Sehr sanfter Login-Rate-Limit-Check: wenige Versuche, dann prüfen ob 429 greift."""
    hits = []
    for _ in range(7):
        status, _, _ = req(
            backend + "/api/v1/auth/login", method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data="username=sectest_noexist@example.com&password=wrong-xyz",
        )
        hits.append(status)
    if 429 in hits:
        log(OK, "Rate-Limit Login", "429 nach mehreren Versuchen (greift)")
    else:
        log(WARN, "Rate-Limit Login", f"kein 429 bei 7 Versuchen ({hits}) – ggf. prüfen")


def check_idor(backend, token, other_doc_id):
    """Optionaler IDOR-Test: eigener Token versucht fremdes Dokument zu laden -> 403/404 erwartet."""
    if not token or not other_doc_id:
        log(INFO, "IDOR-Test übersprungen", "--applicant-token/--other-doc-id nicht gesetzt")
        return
    status, _, _ = req(
        f"{backend}/api/v1/documents/{other_doc_id}/download",
        headers={"Authorization": f"Bearer {token}"},
    )
    (log(OK, "IDOR Dokument", f"fremdes Dokument -> HTTP {status}") if status in (403, 404)
     else log(FAIL, "IDOR Dokument", f"HTTP {status} – evtl. fremder Zugriff möglich!"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--confirm", action="store_true", help="Bestätigt: Ziel gehört dir / ist freigegeben")
    ap.add_argument("--frontend", default="https://www.jobonportal.de")
    ap.add_argument("--backend", default="https://ijp-portal.onrender.com")
    ap.add_argument("--applicant-token", default="")
    ap.add_argument("--other-doc-id", default="")
    ap.add_argument("--skip-rate-limit", action="store_true")
    args = ap.parse_args()

    if not args.confirm:
        print("ABBRUCH: Starte mit --confirm und NUR gegen Systeme, die dir gehören/freigegeben sind.")
        sys.exit(2)

    print(f"\n=== JobOn Security-Test ===\nFrontend: {args.frontend}\nBackend:  {args.backend}\n")
    check_security_headers(args.frontend)
    check_docs_exposed(args.backend)
    check_auth_enforced(args.backend)
    check_cors(args.backend)
    check_sensitive_paths(args.backend, args.frontend)
    if not args.skip_rate_limit:
        check_rate_limit(args.backend)
    check_idor(args.backend, args.applicant_token, args.other_doc_id)

    n = {lv: sum(1 for l, _, _ in _results if l == lv) for lv in (OK, WARN, FAIL, INFO)}
    print(f"\n=== Ergebnis: {n[OK]} PASS · {n[WARN]} WARN · {n[FAIL]} FAIL ===")
    sys.exit(1 if n[FAIL] else 0)


if __name__ == "__main__":
    main()
