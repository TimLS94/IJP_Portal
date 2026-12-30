"use client";

import { createContext, useContext } from "react";

// Seitenlokale Übersetzungen für das Partner-Portal (DE/EN).
// Bewusst getrennt von der globalen react-i18next-Locale, damit die
// partner-spezifischen Texte nicht die großen App-Locale-JSONs aufblähen.

export type PartnerLang = "de" | "en";
type Vars = Record<string, string | number>;

export const PARTNER_STRINGS = {
  de: {
    // Passwort-Gate
    passwordGateTitle: "Partner-Zugang",
    passwordGateHint: "Dieser Link ist passwortgeschützt. Bitte gib das Passwort ein, das du von IJP erhalten hast.",
    passwordPlaceholder: "Passwort",
    openAccess: "Zugang öffnen",
    wrongPassword: "Falsches Passwort.",
    loginFailed: "Login fehlgeschlagen.",

    // Lade-/Fehlerzustände
    loadingApplicants: "Lade Bewerberdaten…",
    accessNotPossible: "Zugriff nicht möglich",
    errLinkNotFound: "Dieser Link existiert nicht.",
    errLinkDisabled: "Dieser Link wurde deaktiviert. Bitte wende dich an IJP.",
    errLoad: "Fehler beim Laden der Daten.",

    // Header + Stats
    partnerView: "Partner-Ansicht",
    overviewSubtitle: "Übersicht Ihrer Bewerber bei IJP International Job Placement",
    asOf: "Stand: {date}",
    totalApplicants: "Bewerber gesamt",
    commissioned: "IJP beauftragt",
    docsComplete: "Dokumente vollständig",

    // Datumsfilter
    orderDate: "IJP-Auftrag Datum:",
    from: "Von",
    to: "Bis",
    filter: "Filtern",
    resetFilter: "Filter zurücksetzen",

    // Student selbst eintragen
    addStudentsTitle: "Studenten selbst eintragen",
    addStudentsHintPre: "Name + E-Mail eintragen → danach öffnet sich in einem neuen Tab das ",
    addStudentsHintStrong: "vollständige Profil-Formular inkl. Dokument-Upload",
    addStudentsHintPost: " (wie bei der normalen Registrierung), das du für den Studenten ausfüllst. Alternativ kannst du deinen Registrierungs-Link verteilen, damit Studenten sich selbst eintragen. Bereits angelegte Studenten kannst du über „Profil & Dokumente ausfüllen“ weiter vervollständigen.",
    close: "Schließen",
    addStudent: "Student hinzufügen",
    firstName: "Vorname",
    lastName: "Nachname",
    emailAddress: "E-Mail-Adresse",
    phoneOptional: "Telefon (optional)",
    studentConsent: "Der Student hat der Übermittlung seiner Daten an IJP International Job Placement zugestimmt.",
    submitStudent: "Student eintragen",
    consentRequired: "Bitte die Einwilligung des Studenten zur Datenübermittlung an IJP bestätigen.",
    couldNotSave: "Konnte nicht gespeichert werden.",
    profileOpenFailed: "Profil konnte nicht geöffnet werden.",

    // Tabelle: leer / Suche / Filter / Export
    noApplicantsInPeriod: "Keine Bewerber im gewählten Zeitraum",
    noApplicantsYet: "Noch keine Bewerber",
    searchPlaceholder: "Suche nach Name oder E-Mail…",
    allStatuses: "Alle Status",
    allJobTypes: "Alle Stellenarten",
    allDocuments: "Alle Dokumente",
    allEmployerWishes: "Alle Wunsch-Arbeitgeber",
    noEmployerWish: "Ohne Wunsch-Arbeitgeber",
    docsCompleteOpt: "Dokumente vollständig",
    docsOpenOpt: "Dokumente offen",
    onlyWithIjpDocs: "Nur mit IJP-Unterlagen",
    reset: "Zurücksetzen",
    exportWerk: "Werksliste",
    exportWerkTitle: "Studentenliste in der Werks-Spaltenvorlage",
    documents: "Dokumente",
    shownOf: "{shown} von {total} angezeigt",
    noMatches: "Keine Treffer für Suche/Filter.",
    exportNoDocs: "Es sind noch keine Unterlagen von IJP bereitgestellt.",
    exportFailed: "Export fehlgeschlagen.",

    // Tabellen-Spaltenköpfe
    colName: "Name",
    colCommissioned: "IJP beauftragt",
    colStatus: "Status",
    colDocuments: "Dokumente",

    // ApplicantRow
    fillProfile: "Profil & Dokumente ausfüllen →",
    editNotEnabled: "Bearbeiten für diesen Link nicht freigegeben (IJP kontaktieren).",
    hasOwnPassword: "🔒 Student hat ein eigenes Passwort – Bearbeitung durch IJP freischaltbar.",
    commissionedOn: "IJP beauftragt am",
    notCommissioned: "Noch nicht beauftragt",
    noRequirements: "Keine Anforderungen",
    requiredShort: "{done}/{total} Pflicht",
    fromIjp: "{count} von IJP",
    driversLicense: "Führerschein",
    driversLicenseYes: "Ja",
    driversLicenseNo: "Nein",
    requiredDocuments: "Pflichtdokumente",
    optionalDocuments: "Optionale Dokumente",
    noDocRequirements: "Keine Dokumentenanforderungen (Stellenart nicht gesetzt)",
    ijpProvidedDocs: "📄 Von IJP bereitgestellte Unterlagen",
    download: "Herunterladen",
    docLoadFailed: "Dokument konnte nicht geladen werden.",

    // Interview-Kandidaten
    interviewTitle: "Kandidaten für Bewerbungsgespräche",
    interviewSubtitle: "Lege Kandidaten für Vorstellungsgespräche an: Name, Sprachkenntnisse und Notizen. Markiere, ob das Gespräch durchgeführt wurde.",
    addCandidate: "Kandidat hinzufügen",
    notes: "Notizen",
    german: "Deutsch",
    english: "Englisch",
    notSpecified: "— keine Angabe —",
    native: "Muttersprache",
    interviewDone: "Gespräch durchgeführt",
    interviewDate: "Datum des Gesprächs",
    cvOptional: "Lebenslauf (PDF, optional)",
    selectedFile: "Ausgewählt: {name}",
    save: "Speichern",
    createCandidate: "Kandidat anlegen",
    noCandidates: "Noch keine Kandidaten angelegt.",
    done: "Durchgeführt",
    doneOn: "Durchgeführt am {date}",
    open: "Offen",
    viewCv: "Lebenslauf ansehen",
    removeShort: "entfernen",
    attachCv: "Lebenslauf (PDF) anhängen",
    markOpen: "Als offen markieren",
    markDone: "Als durchgeführt markieren",
    edit: "Bearbeiten",
    del: "Löschen",
    nameRequired: "Vor- und Nachname erforderlich",
    cvLoadFailed: "Lebenslauf konnte nicht geladen werden.",
    onlyPdf: "Nur PDF-Dateien sind erlaubt.",
    uploadFailed: "Upload fehlgeschlagen.",
    removeCvConfirm: "Lebenslauf entfernen?",
    deleteCandidateConfirm: "Kandidat \"{name}\" wirklich löschen?",

    // Footer
    footerConfidential: "Diese Seite ist vertraulich und nur für autorisierte Partner bestimmt.",

    // Status an IJP melden
    reportStatus: "Status an IJP melden",
    reportStatusHint: "Botschaftstermin, Visum oder Reisedaten – IJP wird benachrichtigt, der Student sieht den Status.",
    statusNone: "— kein Status —",
    statusSaved: "Status an IJP gemeldet",
    statusSaveError: "Status konnte nicht gemeldet werden",
    employerWish: "Wunsch-Arbeitgeber",
    employerWishHint: "Euer Vorschlag an IJP – die endgültige Zuordnung trifft IJP.",
    employerWishNone: "– kein Vorschlag –",
    employerWishSaveError: "Wunsch-Arbeitgeber konnte nicht gespeichert werden",
    travelDateLabel: "Reisedatum",

    // Positionsarten
    pos_studentenferienjob: "Studentenferienjob",
    pos_saisonjob: "Saisonjob",
    pos_fachkraft: "Fachkraft",
    pos_ausbildung: "Ausbildung",
    pos_workandholiday: "Work & Holiday",
  },

  en: {
    passwordGateTitle: "Partner access",
    passwordGateHint: "This link is password-protected. Please enter the password you received from IJP.",
    passwordPlaceholder: "Password",
    openAccess: "Open access",
    wrongPassword: "Wrong password.",
    loginFailed: "Login failed.",

    loadingApplicants: "Loading applicant data…",
    accessNotPossible: "Access not possible",
    errLinkNotFound: "This link does not exist.",
    errLinkDisabled: "This link has been deactivated. Please contact IJP.",
    errLoad: "Error loading data.",

    partnerView: "Partner view",
    overviewSubtitle: "Overview of your applicants at IJP International Job Placement",
    asOf: "As of: {date}",
    totalApplicants: "Total applicants",
    commissioned: "IJP commissioned",
    docsComplete: "Documents complete",

    orderDate: "IJP order date:",
    from: "From",
    to: "To",
    filter: "Filter",
    resetFilter: "Reset filter",

    addStudentsTitle: "Add students yourself",
    addStudentsHintPre: "Enter name + email → a new tab then opens with the ",
    addStudentsHintStrong: "full profile form incl. document upload",
    addStudentsHintPost: " (just like the normal registration) that you fill in for the student. Alternatively, you can share your registration link so students enter themselves. You can complete students you already added via “Fill in profile & documents”.",
    close: "Close",
    addStudent: "Add student",
    firstName: "First name",
    lastName: "Last name",
    emailAddress: "Email address",
    phoneOptional: "Phone (optional)",
    studentConsent: "The student has consented to the transfer of their data to IJP International Job Placement.",
    submitStudent: "Add student",
    consentRequired: "Please confirm the student's consent to transfer their data to IJP.",
    couldNotSave: "Could not be saved.",
    profileOpenFailed: "Profile could not be opened.",

    noApplicantsInPeriod: "No applicants in the selected period",
    noApplicantsYet: "No applicants yet",
    searchPlaceholder: "Search by name or email…",
    allStatuses: "All statuses",
    allJobTypes: "All job types",
    allDocuments: "All documents",
    allEmployerWishes: "All preferred employers",
    noEmployerWish: "Without preferred employer",
    docsCompleteOpt: "Documents complete",
    docsOpenOpt: "Documents pending",
    onlyWithIjpDocs: "Only with IJP documents",
    reset: "Reset",
    exportWerk: "Factory list",
    exportWerkTitle: "Student list in the factory column template",
    documents: "Documents",
    shownOf: "{shown} of {total} shown",
    noMatches: "No matches for search/filter.",
    exportNoDocs: "No documents have been provided by IJP yet.",
    exportFailed: "Export failed.",

    colName: "Name",
    colCommissioned: "IJP commissioned",
    colStatus: "Status",
    colDocuments: "Documents",

    fillProfile: "Fill in profile & documents →",
    editNotEnabled: "Editing is not enabled for this link (please contact IJP).",
    hasOwnPassword: "🔒 The student has their own password – editing can be enabled by IJP.",
    commissionedOn: "IJP commissioned on",
    notCommissioned: "Not commissioned yet",
    noRequirements: "No requirements",
    requiredShort: "{done}/{total} required",
    fromIjp: "{count} from IJP",
    driversLicense: "Driver's license",
    driversLicenseYes: "Yes",
    driversLicenseNo: "No",
    requiredDocuments: "Required documents",
    optionalDocuments: "Optional documents",
    noDocRequirements: "No document requirements (job type not set)",
    ijpProvidedDocs: "📄 Documents provided by IJP",
    download: "Download",
    docLoadFailed: "Document could not be loaded.",

    interviewTitle: "Interview candidates",
    interviewSubtitle: "Add candidates for interviews: name, language skills and notes. Mark whether the interview has taken place.",
    addCandidate: "Add candidate",
    notes: "Notes",
    german: "German",
    english: "English",
    notSpecified: "— not specified —",
    native: "Native",
    interviewDone: "Interview completed",
    interviewDate: "Interview date",
    cvOptional: "CV (PDF, optional)",
    selectedFile: "Selected: {name}",
    save: "Save",
    createCandidate: "Create candidate",
    noCandidates: "No candidates added yet.",
    done: "Completed",
    doneOn: "Completed on {date}",
    open: "Pending",
    viewCv: "View CV",
    removeShort: "remove",
    attachCv: "Attach CV (PDF)",
    markOpen: "Mark as pending",
    markDone: "Mark as completed",
    edit: "Edit",
    del: "Delete",
    nameRequired: "First and last name required",
    cvLoadFailed: "CV could not be loaded.",
    onlyPdf: "Only PDF files are allowed.",
    uploadFailed: "Upload failed.",
    removeCvConfirm: "Remove CV?",
    deleteCandidateConfirm: "Really delete candidate \"{name}\"?",

    footerConfidential: "This page is confidential and intended only for authorized partners.",

    // Report status to IJP
    reportStatus: "Report status to IJP",
    reportStatusHint: "Embassy appointment, visa or travel dates – IJP is notified and the student sees the status.",
    statusNone: "— no status —",
    statusSaved: "Status reported to IJP",
    statusSaveError: "Status could not be reported",
    employerWish: "Preferred employer",
    employerWishHint: "Your suggestion to IJP – IJP makes the final assignment.",
    employerWishNone: "– no suggestion –",
    employerWishSaveError: "Preferred employer could not be saved",
    travelDateLabel: "Travel date",

    pos_studentenferienjob: "Student holiday job",
    pos_saisonjob: "Seasonal job",
    pos_fachkraft: "Skilled worker",
    pos_ausbildung: "Apprenticeship",
    pos_workandholiday: "Work & Holiday",
  },
} as const;

export type PartnerTKey = keyof typeof PARTNER_STRINGS["de"];

export type PartnerT = (key: PartnerTKey, vars?: Vars) => string;

export function makePartnerT(lang: PartnerLang): PartnerT {
  const dict = PARTNER_STRINGS[lang] as Record<string, string>;
  const fallback = PARTNER_STRINGS.de as Record<string, string>;
  return (key, vars) => {
    let s = dict[key] ?? fallback[key] ?? String(key);
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        s = s.split(`{${k}}`).join(String(v));
      }
    }
    return s;
  };
}

// Datums-Locale passend zur Sprache.
export function dateLocale(lang: PartnerLang): string {
  return lang === "en" ? "en-GB" : "de-DE";
}

// Positionsart-Label übersetzen (Fallback: vom Backend geliefertes Label).
export function posLabel(t: PartnerT, posType: string | null | undefined, fallback?: string | null): string {
  if (posType) {
    const key = `pos_${posType}` as PartnerTKey;
    const val = (PARTNER_STRINGS.de as Record<string, string>)[key];
    if (val) return t(key);
  }
  return fallback || "";
}

const Ctx = createContext<{ lang: PartnerLang; t: PartnerT }>({
  lang: "de",
  t: makePartnerT("de"),
});

export const PartnerLangProvider = Ctx.Provider;
export function usePartnerT() { return useContext(Ctx); }
