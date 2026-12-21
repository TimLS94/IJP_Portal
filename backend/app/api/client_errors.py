"""
Browser-Fehler (Frontend-Abstürze, die auf der Fehlerseite landen) per Telegram melden.

Öffentlicher Endpoint (auch Partner-/Betrieb-Portal ohne Login). Schutz:
- strikt begrenzte Feldlängen, kein Request-Body wird weitergegeben außer den Feldern
- Geheimnisse in URLs (Partner-/Betrieb-Token, Query-Strings) werden entfernt
- Drosselung pro IP + Dedup/Global-Limit im alert_service
"""
import html
import re
import time
from typing import Dict, List, Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/client-errors", tags=["Client-Fehler"])

_IP_WINDOW = 600   # 10 min
_IP_MAX = 5        # max. Meldungen je IP und Fenster
_ip_hits: Dict[str, List[float]] = {}


class ClientError(BaseModel):
    message: str = Field("", max_length=2000)
    ref: str = Field("", max_length=40)
    url: str = Field("", max_length=1000)
    user_agent: str = Field("", max_length=400)
    kind: str = Field("page", max_length=20)
    translated: Optional[bool] = None
    lang: str = Field("", max_length=20)


def _ip_allowed(ip: str) -> bool:
    now = time.time()
    hits = [t for t in _ip_hits.get(ip, []) if now - t < _IP_WINDOW]
    if len(hits) >= _IP_MAX:
        _ip_hits[ip] = hits
        return False
    hits.append(now)
    _ip_hits[ip] = hits
    if len(_ip_hits) > 2000:
        _ip_hits.clear()
    return True


def _redact_url(url: str) -> str:
    """Nur Pfad behalten, Query/Fragment weg, lange Token-Segmente maskieren."""
    path = re.sub(r"^https?://[^/]+", "", url or "")
    path = path.split("?", 1)[0].split("#", 1)[0]
    parts = []
    for seg in path.split("/"):
        # Partner-/Betrieb-/Einladungs-Token: lange zufällige Segmente
        if len(seg) >= 16 and re.fullmatch(r"[A-Za-z0-9_\-]+", seg):
            parts.append("…")
        else:
            parts.append(seg)
    return "/".join(parts)[:200] or "/"


def _short_browser(ua: str) -> str:
    ua = ua or ""
    for name in ("Edg", "OPR", "SamsungBrowser", "CriOS", "FxiOS", "Firefox", "Chrome", "Safari"):
        m = re.search(rf"{name}/([\d.]+)", ua)
        if m:
            label = {"Edg": "Edge", "OPR": "Opera", "CriOS": "Chrome iOS", "FxiOS": "Firefox iOS"}.get(name, name)
            os_ = "iOS" if ("iPhone" in ua or "iPad" in ua) else "Android" if "Android" in ua else \
                "Windows" if "Windows" in ua else "macOS" if "Mac OS" in ua else "Linux" if "Linux" in ua else "?"
            return f"{label} {m.group(1).split('.')[0]} / {os_}"
    return ua[:80] or "?"


@router.post("")
def report_client_error(data: ClientError, request: Request):
    ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
          or (request.client.host if request.client else "?"))
    if not _ip_allowed(ip):
        return {"ok": True}

    try:
        from app.services.alert_service import notify_text
        msg = (data.message or "—").strip()[:500]
        path = _redact_url(data.url)
        extra = []
        if data.translated:
            extra.append("🌐 Seite war vom Browser übersetzt")
        if data.lang:
            extra.append(f"Sprache: {html.escape(data.lang)}")
        text = (
            "\U0001F4A5 <b>JobOn Frontend-Fehler</b>"
            + (f" ({html.escape(data.kind)})" if data.kind and data.kind != "page" else "") + "\n"
            f"<code>{html.escape(path)}</code>\n"
            f"<b>Code:</b> {html.escape(data.ref or '—')}\n"
            f"<b>Browser:</b> {html.escape(_short_browser(data.user_agent))}\n"
            + ("\n".join(extra) + "\n" if extra else "")
            + f"\n<pre>{html.escape(msg)}</pre>"
        )
        notify_text(f"client:{msg[:120]}:{path}", text)
    except Exception:
        pass
    return {"ok": True}
