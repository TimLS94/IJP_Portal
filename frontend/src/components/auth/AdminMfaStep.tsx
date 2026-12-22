"use client";

import { useEffect, useRef, useState } from "react";
import QRCode from "qrcode";
import { ShieldCheck, Loader2, Copy, Check, KeyRound } from "lucide-react";
import { authAPI } from "@/lib/api";
import { getErrorMessage } from "@/lib/errors";

export interface MfaChallenge {
  mfa_token: string;
  mfa_setup: boolean;
  email: string;
}

interface SessionResult {
  access_token: string;
  user: { id: number; email: string; role: "applicant" | "company" | "admin" };
  backup_codes?: string[];
  used_backup_code?: boolean;
  backup_codes_left?: number;
}

/**
 * Zweiter Login-Schritt für Admins: Einrichtung (QR-Code scannen) oder Code-Eingabe.
 * Ruft onDone erst auf, wenn die Sitzung ausgestellt wurde (bei Einrichtung erst
 * nach Bestätigung, dass die Notfall-Codes gesichert wurden).
 */
export default function AdminMfaStep({
  challenge,
  onDone,
  onCancel,
}: {
  challenge: MfaChallenge;
  onDone: (token: string, user: SessionResult["user"], info?: { backupCodesLeft?: number; usedBackup?: boolean }) => void;
  onCancel: () => void;
}) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [setup, setSetup] = useState<{ secret: string; qr: string } | null>(null);
  const [useBackup, setUseBackup] = useState(false);
  const [backupResult, setBackupResult] = useState<SessionResult | null>(null);
  const [copied, setCopied] = useState(false);
  const [saved, setSaved] = useState(false);

  // Setup genau einmal starten (jeder Aufruf erzeugt ein neues Geheimnis –
  // ein doppelter Aufruf würde den angezeigten QR-Code ungültig machen).
  const setupStarted = useRef(false);
  useEffect(() => {
    if (!challenge.mfa_setup || setupStarted.current) return;
    setupStarted.current = true;
    (async () => {
      try {
        const r = await authAPI.mfaSetup(challenge.mfa_token);
        const qr = await QRCode.toDataURL(r.data.otpauth_uri, { margin: 1, width: 220 });
        setSetup({ secret: r.data.secret, qr });
      } catch (e) {
        setError(getErrorMessage(e, "Einrichtung konnte nicht gestartet werden."));
      }
    })();
  }, [challenge]);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (challenge.mfa_setup) {
        const r = await authAPI.mfaEnable(challenge.mfa_token, code);
        setBackupResult(r.data);
      } else {
        const r = await authAPI.mfaVerify(challenge.mfa_token, code);
        onDone(r.data.access_token, r.data.user, { usedBackup: r.data.used_backup_code, backupCodesLeft: r.data.backup_codes_left });
      }
    } catch (e) {
      setError(getErrorMessage(e, "Code konnte nicht geprüft werden."));
      setCode("");
    } finally {
      setBusy(false);
    }
  };

  // Nach der Einrichtung: Notfall-Codes einmalig anzeigen
  if (backupResult?.backup_codes) {
    const text = backupResult.backup_codes.join("\n");
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-2 text-green-700">
          <ShieldCheck className="h-6 w-6" />
          <p className="font-semibold">Zwei-Faktor-Anmeldung ist eingerichtet</p>
        </div>
        <p className="text-sm text-gray-700">
          Das sind deine <strong>Notfall-Codes</strong>. Jeder funktioniert genau einmal, falls du dein Handy
          nicht dabei hast oder verlierst. <strong>Sie werden nur jetzt angezeigt</strong> – sicher aufbewahren
          (z.B. Passwort-Manager oder ausgedruckt), nicht im selben Gerät wie die Authenticator-App.
        </p>
        <div className="grid grid-cols-2 gap-2 font-mono text-sm bg-gray-50 border border-gray-200 rounded-lg p-3">
          {backupResult.backup_codes.map((c) => <span key={c}>{c}</span>)}
        </div>
        <button
          type="button"
          onClick={async () => { try { await navigator.clipboard.writeText(text); setCopied(true); } catch { /* ignore */ } }}
          className="btn-secondary w-full flex items-center justify-center gap-2"
        >
          {copied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />} {copied ? "Kopiert" : "Codes kopieren"}
        </button>
        <label className="flex items-start gap-2 text-sm text-gray-700">
          <input type="checkbox" className="mt-0.5 h-4 w-4" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
          Ich habe die Notfall-Codes sicher gespeichert.
        </label>
        <button
          type="button"
          disabled={!saved}
          onClick={() => onDone(backupResult.access_token, backupResult.user)}
          className="btn-primary w-full py-3 font-semibold disabled:opacity-50"
        >
          Weiter zum Admin-Bereich
        </button>
      </div>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="flex items-center gap-2 text-gray-900">
        <ShieldCheck className="h-6 w-6 text-primary-600" />
        <p className="font-semibold">Zwei-Faktor-Anmeldung</p>
      </div>

      {challenge.mfa_setup ? (
        <>
          <p className="text-sm text-gray-700">
            Für Admin-Konten ist ein zweiter Faktor Pflicht. Einmalig einrichten:
          </p>
          <ol className="text-sm text-gray-700 list-decimal pl-5 space-y-1">
            <li>Authenticator-App öffnen (z.B. Google Authenticator, Microsoft Authenticator, 1Password).</li>
            <li>QR-Code scannen.</li>
            <li>Den 6-stelligen Code aus der App unten eingeben.</li>
          </ol>
          <div className="flex flex-col items-center gap-2">
            {setup ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={setup.qr} alt="QR-Code für die Authenticator-App" className="h-[220px] w-[220px] border border-gray-200 rounded-lg" />
            ) : (
              !error && <Loader2 className="h-8 w-8 animate-spin text-primary-600 my-10" />
            )}
            {setup && (
              <p className="text-xs text-gray-500 text-center">
                Scannen nicht möglich? Schlüssel manuell eingeben:<br />
                <span className="font-mono text-gray-800 break-all select-all">{setup.secret}</span>
              </p>
            )}
          </div>
        </>
      ) : (
        <p className="text-sm text-gray-700">
          {useBackup
            ? "Gib einen deiner Notfall-Codes ein (Format XXXXX-XXXXX). Jeder Code funktioniert nur einmal."
            : "Gib den 6-stelligen Code aus deiner Authenticator-App ein."}
        </p>
      )}

      <input
        type="text"
        inputMode={useBackup ? "text" : "numeric"}
        autoComplete="one-time-code"
        autoFocus
        maxLength={useBackup ? 11 : 6}
        placeholder={useBackup ? "XXXXX-XXXXX" : "123456"}
        value={code}
        onChange={(e) => setCode(useBackup ? e.target.value.toUpperCase() : e.target.value.replace(/\D/g, ""))}
        className="input-styled text-center text-2xl tracking-[0.4em] font-mono"
      />
      {error && <p className="text-sm text-red-600">{error}</p>}

      <button
        type="submit"
        disabled={busy || (useBackup ? code.length < 10 : code.length !== 6)}
        className="btn-primary w-full py-3 flex items-center justify-center text-lg font-semibold disabled:opacity-50"
      >
        {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : challenge.mfa_setup ? "Einrichten & anmelden" : "Anmelden"}
      </button>

      <div className="flex justify-between text-sm">
        <button type="button" onClick={onCancel} className="text-gray-500 hover:text-gray-700">Abbrechen</button>
        {!challenge.mfa_setup && (
          <button
            type="button"
            onClick={() => { setUseBackup((v) => !v); setCode(""); setError(null); }}
            className="text-primary-600 hover:text-primary-700 inline-flex items-center gap-1"
          >
            <KeyRound className="h-4 w-4" /> {useBackup ? "App-Code verwenden" : "Notfall-Code verwenden"}
          </button>
        )}
      </div>
    </form>
  );
}
