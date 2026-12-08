"use client";

import { useState, useEffect, useRef } from "react";
import { documentServiceAPI } from "@/lib/api";
import { FileText, Search, Loader2, Download, User } from "lucide-react";
import toast from "react-hot-toast";

interface Template { id: string; label: string; lang: string; }
interface Person {
  vorname: string; nachname: string; geburtsdatum: string; nationalitaet: string;
  strasse: string; hausnummer: string; plz: string; ort: string; email: string; telefon: string;
}
interface ApplicantHit { applicant_id: number; label: string; person: Person; }
interface CompanyHit { company_id: number; label: string; name_anschrift: string; }
interface Anlage1 {
  name_anschrift: string; beginn: string; arbeitsort: string; taetigkeit: string;
  arbeitszeit: string; entgelt: string; urlaub: string; kuendigung: string; tarif: string;
}

const EMPTY_PERSON: Person = {
  vorname: "", nachname: "", geburtsdatum: "", nationalitaet: "",
  strasse: "", hausnummer: "", plz: "", ort: "", email: "", telefon: "",
};
const EMPTY_ANLAGE1: Anlage1 = {
  name_anschrift: "", beginn: "", arbeitsort: "", taetigkeit: "",
  arbeitszeit: "", entgelt: "", urlaub: "", kuendigung: "", tarif: "",
};

export default function DokumenteService() {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [templateId, setTemplateId] = useState<string>("");
  const [person, setPerson] = useState<Person>({ ...EMPTY_PERSON });

  const [betrag, setBetrag] = useState("600,00");
  const [rate1, setRate1] = useState("200,00");
  const [rateFolge, setRateFolge] = useState("100,00");
  const [rateAnzahl, setRateAnzahl] = useState("4");

  const [anlage1, setAnlage1] = useState<Anlage1>({ ...EMPTY_ANLAGE1 });
  const [generating, setGenerating] = useState(false);

  // Personensuche (zum Vorbefüllen)
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<ApplicantHit[]>([]);
  const [open, setOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const comboRef = useRef<HTMLDivElement>(null);

  // Firmensuche (Arbeitgeber, Anlage 1 Feld 1)
  const [coQuery, setCoQuery] = useState("");
  const [coResults, setCoResults] = useState<CompanyHit[]>([]);
  const [coOpen, setCoOpen] = useState(false);
  const [coSearching, setCoSearching] = useState(false);
  const coRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    documentServiceAPI.listTemplates()
      .then((r) => {
        const t: Template[] = r.data.templates || [];
        setTemplates(t);
        if (t.length) setTemplateId(t[0].id);
      })
      .catch(() => toast.error("Vorlagen konnten nicht geladen werden"));
  }, []);

  // Debounced Suche
  useEffect(() => {
    if (!open) return;
    const h = setTimeout(async () => {
      setSearching(true);
      try {
        const r = await documentServiceAPI.searchApplicants(query);
        setResults(r.data.applicants || []);
      } catch { /* ignore */ }
      finally { setSearching(false); }
    }, 250);
    return () => clearTimeout(h);
  }, [query, open]);

  // Klick außerhalb schließt die Suche
  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (comboRef.current && !comboRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [open]);

  // Firmensuche
  useEffect(() => {
    if (!coOpen) return;
    const h = setTimeout(async () => {
      setCoSearching(true);
      try {
        const r = await documentServiceAPI.searchCompanies(coQuery);
        setCoResults(r.data.companies || []);
      } catch { /* ignore */ }
      finally { setCoSearching(false); }
    }, 250);
    return () => clearTimeout(h);
  }, [coQuery, coOpen]);

  useEffect(() => {
    if (!coOpen) return;
    const onClick = (e: MouseEvent) => {
      if (coRef.current && !coRef.current.contains(e.target as Node)) setCoOpen(false);
    };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, [coOpen]);

  const pickApplicant = (hit: ApplicantHit) => {
    setPerson({ ...EMPTY_PERSON, ...hit.person });
    setQuery(hit.label);
    setOpen(false);
  };

  const pickCompany = (hit: CompanyHit) => {
    setAnlage1((a) => ({ ...a, name_anschrift: hit.name_anschrift }));
    setCoQuery(hit.label);
    setCoOpen(false);
  };

  const setField = (k: keyof Person, v: string) => setPerson((p) => ({ ...p, [k]: v }));
  const setA1 = (k: keyof Anlage1, v: string) => setAnlage1((a) => ({ ...a, [k]: v }));

  const generate = async () => {
    if (!templateId) { toast.error("Bitte eine Vorlage wählen"); return; }
    if (!person.vorname.trim() && !person.nachname.trim()) {
      toast.error("Bitte mindestens Vor- oder Nachname angeben"); return;
    }
    setGenerating(true);
    try {
      const res = await documentServiceAPI.generate(templateId, {
        person,
        betrag, rate1, rate_folge: rateFolge, rate_anzahl: rateAnzahl,
        anlage1,
      });
      // Dateiname aus Header oder Fallback
      let filename = `Vermittlungsvertrag_${person.vorname}_${person.nachname}.docx`.replace(/\s+/g, "_");
      const cd = res.headers?.["content-disposition"] as string | undefined;
      const m = cd?.match(/filename="?([^"]+)"?/);
      if (m) filename = m[1];
      const url = URL.createObjectURL(res.data);
      const a = document.createElement("a");
      a.href = url; a.download = filename;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      toast.success("Word-Dokument erstellt");
    } catch {
      toast.error("Dokument konnte nicht erstellt werden");
    } finally {
      setGenerating(false);
    }
  };

  const field = (label: string, k: keyof Person, opts?: { placeholder?: string; col?: string }) => (
    <div className={opts?.col}>
      <label className="text-xs text-gray-500 block mb-1">{label}</label>
      <input
        className="input-styled"
        value={person[k]}
        placeholder={opts?.placeholder}
        onChange={(e) => setField(k, e.target.value)}
      />
    </div>
  );

  return (
    <div className="max-w-4xl mx-auto px-4 py-8">
      <div className="flex items-center gap-3 mb-1">
        <FileText className="h-7 w-7 text-blue-600" />
        <h1 className="text-2xl font-bold text-gray-900">Dokumentenservice</h1>
      </div>
      <p className="text-gray-500 mb-6">Vertrag aus Vorlage befüllen und als Word-Datei herunterladen.</p>

      {/* 1. Vorlage / Sprache */}
      <div className="card p-4 mb-5">
        <h2 className="font-semibold text-gray-900 mb-3">1. Vorlage &amp; Sprache</h2>
        <div className="flex flex-wrap gap-2">
          {templates.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTemplateId(t.id)}
              className={`px-4 py-2 rounded-lg border text-sm font-medium transition-colors ${
                templateId === t.id
                  ? "bg-blue-600 text-white border-blue-600"
                  : "bg-white text-gray-700 border-gray-300 hover:bg-gray-50"
              }`}
            >
              {t.label}
            </button>
          ))}
          {templates.length === 0 && <p className="text-sm text-gray-400">Keine Vorlagen vorhanden.</p>}
        </div>
      </div>

      {/* 2. Person */}
      <div className="card p-4 mb-5">
        <h2 className="font-semibold text-gray-900 mb-3">2. Person</h2>

        {/* Suche zum Vorbefüllen */}
        <div className="relative mb-4" ref={comboRef}>
          <label className="text-xs text-gray-500 block mb-1">Bestehende Person suchen (optional)</label>
          <div className="relative">
            <Search className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              className="input-styled pl-9"
              placeholder="Name eingeben zum Vorbefüllen…"
              value={query}
              onChange={(e) => { setQuery(e.target.value); setOpen(true); }}
              onFocus={() => setOpen(true)}
            />
          </div>
          {open && (
            <div className="absolute z-20 mt-1 w-full bg-white border border-gray-200 rounded-xl shadow-lg max-h-64 overflow-y-auto">
              {searching && <div className="flex justify-center py-3"><Loader2 className="h-5 w-5 text-blue-600 animate-spin" /></div>}
              {!searching && results.length === 0 && (
                <p className="text-sm text-gray-400 px-3 py-3 text-center">Keine Treffer</p>
              )}
              {!searching && results.map((hit) => (
                <button
                  key={hit.applicant_id}
                  type="button"
                  onMouseDown={(e) => { e.preventDefault(); pickApplicant(hit); }}
                  className="w-full text-left px-3 py-2 hover:bg-gray-50 text-sm flex items-center gap-2"
                >
                  <User className="h-4 w-4 text-gray-400 shrink-0" />
                  <span className="truncate">{hit.label}{hit.person.email ? ` · ${hit.person.email}` : ""}</span>
                </button>
              ))}
            </div>
          )}
          <p className="text-xs text-gray-400 mt-1">Oder die Felder unten direkt ausfüllen.</p>
        </div>

        {/* Editierbare Felder */}
        <div className="grid sm:grid-cols-2 gap-3">
          {field("Vorname", "vorname")}
          {field("Nachname", "nachname")}
          {field("Geburtsdatum", "geburtsdatum", { placeholder: "TT.MM.JJJJ" })}
          {field("Staatsangehörigkeit", "nationalitaet", { placeholder: "z. B. Usbekisch" })}
          {field("Straße", "strasse")}
          {field("Hausnummer", "hausnummer")}
          {field("PLZ", "plz")}
          {field("Ort", "ort")}
          {field("E-Mail", "email")}
          {field("Telefon", "telefon")}
        </div>
      </div>

      {/* 3. Beträge */}
      <div className="card p-4 mb-5">
        <h2 className="font-semibold text-gray-900 mb-1">3. Vergütung</h2>
        <p className="text-xs text-gray-400 mb-3">Nur die Zahl eingeben (die Währung steht fest in der Vorlage).</p>
        <div className="grid sm:grid-cols-4 gap-3">
          <div>
            <label className="text-xs text-gray-500 block mb-1">Gesamtbetrag</label>
            <input className="input-styled" value={betrag} onChange={(e) => setBetrag(e.target.value)} />
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Erste Rate</label>
            <input className="input-styled" value={rate1} onChange={(e) => setRate1(e.target.value)} />
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Folgerate</label>
            <input className="input-styled" value={rateFolge} onChange={(e) => setRateFolge(e.target.value)} />
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Anzahl Folgeraten</label>
            <input className="input-styled" value={rateAnzahl} onChange={(e) => setRateAnzahl(e.target.value)} />
          </div>
        </div>
      </div>

      {/* 4. Anlage 1 */}
      <div className="card p-4 mb-5">
        <h2 className="font-semibold text-gray-900 mb-1">4. Anlage 1 – Angaben zum Arbeitsplatz <span className="font-normal text-gray-400 text-sm">(optional)</span></h2>
        <p className="text-xs text-gray-400 mb-3">Leer gelassene Felder bleiben im Dokument frei. Feld 10 (Beratungsstelle „Faire Integration") ist fest hinterlegt.</p>

        {/* Arbeitgeber aus DB suchen (Feld 1) */}
        <div className="relative mb-2" ref={coRef}>
          <label className="text-xs text-gray-500 block mb-1">Arbeitgeber aus Datenbank suchen (optional)</label>
          <div className="relative">
            <Search className="h-4 w-4 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              className="input-styled pl-9"
              placeholder="Firmenname eingeben…"
              value={coQuery}
              onChange={(e) => { setCoQuery(e.target.value); setCoOpen(true); }}
              onFocus={() => setCoOpen(true)}
            />
          </div>
          {coOpen && (
            <div className="absolute z-20 mt-1 w-full bg-white border border-gray-200 rounded-xl shadow-lg max-h-64 overflow-y-auto">
              {coSearching && <div className="flex justify-center py-3"><Loader2 className="h-5 w-5 text-blue-600 animate-spin" /></div>}
              {!coSearching && coResults.length === 0 && <p className="text-sm text-gray-400 px-3 py-3 text-center">Keine Treffer</p>}
              {!coSearching && coResults.map((hit) => (
                <button key={hit.company_id} type="button"
                  onMouseDown={(e) => { e.preventDefault(); pickCompany(hit); }}
                  className="w-full text-left px-3 py-2 hover:bg-gray-50 text-sm truncate">
                  {hit.label}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="grid gap-3">
          <div>
            <label className="text-xs text-gray-500 block mb-1">1. Name und Anschrift des Arbeitgebers</label>
            <textarea className="input-styled" rows={2} value={anlage1.name_anschrift}
              onChange={(e) => setA1("name_anschrift", e.target.value)}
              placeholder="Firma, Straße Nr., PLZ Ort" />
          </div>
          <div className="grid sm:grid-cols-2 gap-3">
            <div><label className="text-xs text-gray-500 block mb-1">2. Beginn und Dauer</label>
              <input className="input-styled" value={anlage1.beginn} onChange={(e) => setA1("beginn", e.target.value)} placeholder="z. B. 01.06.2027, 3 Monate" /></div>
            <div><label className="text-xs text-gray-500 block mb-1">3. Arbeitsort</label>
              <input className="input-styled" value={anlage1.arbeitsort} onChange={(e) => setA1("arbeitsort", e.target.value)} /></div>
            <div><label className="text-xs text-gray-500 block mb-1">4. Tätigkeit</label>
              <input className="input-styled" value={anlage1.taetigkeit} onChange={(e) => setA1("taetigkeit", e.target.value)} /></div>
            <div><label className="text-xs text-gray-500 block mb-1">5. Arbeitszeit</label>
              <input className="input-styled" value={anlage1.arbeitszeit} onChange={(e) => setA1("arbeitszeit", e.target.value)} placeholder="z. B. 40 Std./Woche" /></div>
            <div><label className="text-xs text-gray-500 block mb-1">6. Arbeitsentgelt (inkl. Abzüge)</label>
              <input className="input-styled" value={anlage1.entgelt} onChange={(e) => setA1("entgelt", e.target.value)} placeholder="z. B. 14,00 €/Std., Abzug Unterkunft" /></div>
            <div><label className="text-xs text-gray-500 block mb-1">7. Bezahlter Urlaub</label>
              <input className="input-styled" value={anlage1.urlaub} onChange={(e) => setA1("urlaub", e.target.value)} /></div>
            <div><label className="text-xs text-gray-500 block mb-1">8. Kündigungsfristen</label>
              <input className="input-styled" value={anlage1.kuendigung} onChange={(e) => setA1("kuendigung", e.target.value)} /></div>
            <div><label className="text-xs text-gray-500 block mb-1">9. Tarifverträge / Vereinbarungen</label>
              <input className="input-styled" value={anlage1.tarif} onChange={(e) => setA1("tarif", e.target.value)} /></div>
          </div>
        </div>
      </div>

      {/* Generieren */}
      <button
        type="button"
        onClick={generate}
        disabled={generating}
        className="inline-flex items-center gap-2 bg-blue-600 text-white px-6 py-2.5 rounded-lg text-sm font-semibold hover:bg-blue-700 disabled:opacity-50"
      >
        {generating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
        Word-Dokument erstellen
      </button>
    </div>
  );
}
