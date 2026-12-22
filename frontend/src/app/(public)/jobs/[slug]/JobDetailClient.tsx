"use client";

import { apiErrorDetail } from "@/lib/errors";
import { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { applicationsAPI, jobsAPI, documentsAPI, resolveFileUrl } from "@/lib/api";
import { trackJobView, trackJobApply, trackJobLike, trackExternalJobClick, trackJobContactClick } from "@/lib/analytics";
import { sanitizeHtml } from "@/lib/sanitize";
import { toast } from "react-hot-toast";
import { useTranslation } from "react-i18next";
import {
  MapPin,
  Calendar,
  Building2,
  Euro,
  Clock,
  ArrowLeft,
  Send,
  Heart,
  Home,
  Briefcase,
  Phone,
  Mail,
  User,
  Globe,
  Globe2,
  Languages,
  ClipboardList,
  ExternalLink,
  Loader2,
  CheckCircle,
  AlertTriangle,
  Flag,
} from "lucide-react";

const JOB_LANGUAGES = [
  { code: "de", name: "Deutsch", flag: "🇩🇪" },
  { code: "en", name: "English", flag: "🇬🇧" },
  { code: "es", name: "Español", flag: "🇪🇸" },
  { code: "ru", name: "Русский", flag: "🇷🇺" },
];


interface OtherLanguage {
  language: string;
  level: string;
  importance?: string;
}

interface Company {
  id: number;
  name: string;
  logo_url?: string;
  industry?: string;
  city?: string;
  country?: string;
  description?: string;
  website?: string;
}

interface Job {
  id: number;
  slug: string;
  title: string;
  description: string;
  tasks?: string;
  requirements?: string;
  benefits?: string;
  location: string;
  address?: string;
  postal_code?: string;
  country?: string;
  salary_min?: number;
  salary_max?: number;
  salary_type?: string;
  employment_type?: string;
  position_type?: string;  // Legacy: Einzelauswahl
  position_types?: string[];  // NEU: Mehrfachauswahl
  german_level?: string;
  english_level?: string;
  german_importance?: string;
  english_importance?: string;
  other_languages?: OtherLanguage[];
  remote_possible?: boolean;
  accommodation_provided?: boolean;
  start_date?: string;
  end_date?: string;
  contact_person?: string;
  contact_phone?: string;
  contact_email?: string;
  created_at: string;
  published_at?: string;
  valid_until?: string;
  translations?: Record<string, Record<string, string>>;
  available_languages?: string[];
  is_external?: boolean;
  external_source?: string;
  external_url?: string;
  external_employer_name?: string;
  company: Company;
}

interface Props {
  initialJob: Job;
  slug: string;
  // Erzwingt eine feste Anzeige-Sprache (z.B. "en" auf /en/jobs/...).
  // Gesetzt -> initialer SSR-Render in dieser Sprache, keine Kopplung an i18n/Navbar.
  forceLang?: string;
}

const positionTypeLabelsByLang: Record<string, Record<string, string>> = {
  de: { general: "Allgemein", studentenferienjob: "Studentenferienjob", saisonjob: "Saisonjob", workandholiday: "Work & Holiday", fachkraft: "Fachkraft", ausbildung: "Ausbildung" },
  en: { general: "General", studentenferienjob: "Student holiday job", saisonjob: "Seasonal job", workandholiday: "Work & Holiday", fachkraft: "Skilled worker", ausbildung: "Apprenticeship" },
  es: { general: "General", studentenferienjob: "Trabajo de vacaciones para estudiantes", saisonjob: "Trabajo de temporada", workandholiday: "Work & Holiday", fachkraft: "Trabajador cualificado", ausbildung: "Formación profesional" },
  ru: { general: "Общее", studentenferienjob: "Студенческая подработка", saisonjob: "Сезонная работа", workandholiday: "Work & Holiday", fachkraft: "Квалифицированный специалист", ausbildung: "Профессиональное обучение" },
};

const employmentTypeLabelsByLang: Record<string, Record<string, string>> = {
  de: { fulltime: "Vollzeit", parttime: "Teilzeit", both: "Vollzeit oder Teilzeit", mini_job: "Minijob", seasonal: "Saisonarbeit", internship: "Praktikum" },
  en: { fulltime: "Full-time", parttime: "Part-time", both: "Full-time or part-time", mini_job: "Mini job", seasonal: "Seasonal", internship: "Internship" },
  es: { fulltime: "Tiempo completo", parttime: "Tiempo parcial", both: "Tiempo completo o parcial", mini_job: "Minijob", seasonal: "Trabajo de temporada", internship: "Prácticas" },
  ru: { fulltime: "Полная занятость", parttime: "Частичная занятость", both: "Полная или частичная занятость", mini_job: "Мини-работа", seasonal: "Сезонная работа", internship: "Стажировка" },
};

const notRequiredByLang: Record<string, string> = {
  de: "Nicht erforderlich", en: "Not required", es: "No requerido", ru: "Не требуется",
};

const JOB_UI_TEXT: Record<string, Record<string, string>> = {
  de: { remote: "Remote möglich", accommodation: "🏠 Unterkunft vorhanden" },
  en: { remote: "Remote possible", accommodation: "🏠 Accommodation provided" },
  es: { remote: "Trabajo remoto posible", accommodation: "🏠 Alojamiento incluido" },
  ru: { remote: "Возможна удалённая работа", accommodation: "🏠 Жильё предоставляется" },
};

const LANGUAGE_LEVEL_CODES: Record<string, string> = {
  a1: "A1", a2: "A2", b1: "B1", b2: "B2", c1: "C1", c2: "C2",
  basic: "A2", good: "B1", fluent: "C1",
};

const languageLevelColors: Record<string, string> = {
  a1: "bg-yellow-100 text-yellow-800",
  a2: "bg-yellow-100 text-yellow-800",
  b1: "bg-blue-100 text-blue-800",
  b2: "bg-blue-200 text-blue-900",
  c1: "bg-green-100 text-green-800",
  c2: "bg-green-200 text-green-900",
  basic: "bg-yellow-100 text-yellow-800",
  good: "bg-blue-100 text-blue-800",
  fluent: "bg-green-100 text-green-800",
};

const countryFlag = (c?: string): string =>
  ({ DE: "🇩🇪", AT: "🇦🇹", CH: "🇨🇭" }[(c || "DE").toUpperCase()] || "🇩🇪");

const positionTypeColors: Record<string, string> = {
  general: "bg-gray-100 text-gray-800 border-gray-200",
  studentenferienjob: "bg-blue-100 text-blue-800 border-blue-200",
  saisonjob: "bg-orange-100 text-orange-800 border-orange-200",
  workandholiday: "bg-pink-100 text-pink-800 border-pink-200",
  fachkraft: "bg-purple-100 text-purple-800 border-purple-200",
  ausbildung: "bg-green-100 text-green-800 border-green-200",
};

export default function JobDetailClient({ initialJob, slug, forceLang }: Props) {
  const router = useRouter();
  const { t, i18n } = useTranslation();
  const { isAuthenticated, isApplicant } = useAuth();
  const [liked, setLiked] = useState(false);
  const [applying, setApplying] = useState(false);
  const [applied, setApplied] = useState(false);
  const [message, setMessage] = useState("");
  const [showApplyForm, setShowApplyForm] = useState(false);
  const [profileIncomplete, setProfileIncomplete] = useState(false);
  const [profileError, setProfileError] = useState("");
  const [showReportModal, setShowReportModal] = useState(false);
  const [reportReason, setReportReason] = useState("");
  const [reportNote, setReportNote] = useState("");
  const [reporting, setReporting] = useState(false);
  const [reported, setReported] = useState(false);
  const [myDocuments, setMyDocuments] = useState<{ id: number; file_name: string; original_name?: string; document_type: string; type_label?: string }[]>([]);
  const [selectedDocIds, setSelectedDocIds] = useState<number[]>([]);
  const [applyWorkAuthorized, setApplyWorkAuthorized] = useState<boolean | null>(null);
  const [applyNeedsSupport, setApplyNeedsSupport] = useState(false);
  const job = initialJob;

  const parsedTranslations: Record<string, Record<string, string>> | undefined = (() => {
    if (!job.translations) return undefined;
    if (typeof job.translations === "string") {
      try { return JSON.parse(job.translations); } catch { return undefined; }
    }
    return job.translations;
  })();

  const getAvailableLangs = () =>
    (job.available_languages || ["de"]).filter(lc =>
      lc === "de" || (parsedTranslations?.[lc]?.title?.trim() || parsedTranslations?.[lc]?.description?.trim())
    );

  const resolveDisplayLang = (lng: string) => {
    const code = lng.split("-")[0];
    const available = getAvailableLangs();
    return available.includes(code) ? code : "de";
  };

  const [displayLanguage, setDisplayLanguage] = useState(() =>
    forceLang ? resolveDisplayLang(forceLang) : resolveDisplayLang(i18n.language || "de")
  );

  // Label-Helfer richten sich nach der angezeigten Job-Sprache (displayLanguage)
  const posLabel = (key: string) =>
    positionTypeLabelsByLang[displayLanguage]?.[key] ?? positionTypeLabelsByLang.de[key] ?? key;
  const empLabel = (key: string) =>
    employmentTypeLabelsByLang[displayLanguage]?.[key] ?? employmentTypeLabelsByLang.de[key] ?? key;
  const langLevelLabel = (key: string) =>
    LANGUAGE_LEVEL_CODES[key] ??
    (key === "not_required" ? (notRequiredByLang[displayLanguage] ?? notRequiredByLang.de) : key);
  const jobUi = (key: string) =>
    JOB_UI_TEXT[displayLanguage]?.[key] ?? JOB_UI_TEXT.de[key];

  // Job-Sprache und UI-Sprache (Navbar) sind gekoppelt: Ändert sich die globale
  // Sprache (z.B. über die Navbar), folgt die angezeigte Job-Sprache – und umgekehrt
  // ruft der Job-Umschalter i18n.changeLanguage auf.
  useEffect(() => {
    // Auf /en/jobs/... ist die Job-Sprache fest (forceLang) und folgt NICHT der Navbar,
    // damit die URL-Sprache und der SSR-Inhalt konsistent bleiben. Wir setzen stattdessen
    // die globale UI-Sprache einmalig passend zur URL.
    if (forceLang) {
      const code = forceLang.split("-")[0];
      if ((i18n.language || "de").split("-")[0] !== code) {
        i18n.changeLanguage(code);
      }
      return;
    }
    setDisplayLanguage(resolveDisplayLang(i18n.language || "de"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [i18n.language]);

  useEffect(() => {
    if (isAuthenticated && isApplicant) {
      documentsAPI.list().then((r: any) => setMyDocuments(r.data || []));
    }
  }, [isAuthenticated, isApplicant]);

  useEffect(() => {
    try { trackJobView(job.id, job.title, !!job.is_external); } catch {}
  }, [job.id]);

  const getTranslatedText = (field: "title" | "description" | "tasks" | "requirements" | "benefits"): string => {
    if (displayLanguage === "de") return job[field] || "";
    const translation = parsedTranslations?.[displayLanguage]?.[field];
    return translation || job[field] || "";
  };

  const textToHtml = (text: string): string => {
    if (!text) return "";
    // Enthält der Text bereits HTML, wird er NUR bereinigt gerendert (Schutz vor
    // Stored XSS – Stellen-Texte kommen u.a. von Firmen, Scraping und KI-Import).
    // Reiner Text bekommt Zeilenumbrüche, wird dann ebenfalls bereinigt.
    const html = /<[a-z][\s\S]*>/i.test(text) ? text : text.replace(/\n/g, "<br>");
    return sanitizeHtml(html);
  };

  const getLabel = (key: string): string => t(`jobDetail.${key}`, key);

  const handleApply = async () => {
    if (!isAuthenticated) {
      toast.error(t("jobDetail.loginToApply"));
      router.push("/login");
      return;
    }

    if (!isApplicant) {
      toast.error(t("jobDetail.onlyApplicants"));
      return;
    }

    const jc = (job.country || "DE").toUpperCase();
    const needsWorkAuthQ = jc === "AT" || jc === "CH";
    if (needsWorkAuthQ && applyWorkAuthorized === null) {
      toast.error(t("jobDetail.answerWorkAuth"));
      return;
    }

    setApplying(true);
    try {
      const response = await applicationsAPI.create({
        job_posting_id: job.id,
        applicant_message: message || undefined,
        ...(needsWorkAuthQ ? {
          work_authorized: applyWorkAuthorized,
          needs_employer_support: applyWorkAuthorized === false ? applyNeedsSupport : false,
        } : {}),
      });
      const newApp = response.data;
      if (selectedDocIds.length > 0 && newApp?.id) {
        try {
          await applicationsAPI.shareDocuments(newApp.id, selectedDocIds);
        } catch {}
      }
      toast.success(t("jobDetail.applySuccess"));
      setApplied(true);
      setShowApplyForm(false);
      try { trackJobApply(job.id, job.title); } catch {}
    } catch (error) {
      const errorMessage = apiErrorDetail(error, "Bewerbung fehlgeschlagen");
      // Prüfen ob Pflichtfelder fehlen
      if (errorMessage.includes("Pflichtfeld fehlt") || errorMessage.includes("Profil")) {
        setProfileIncomplete(true);
        setProfileError(errorMessage);
      } else {
        toast.error(errorMessage);
      }
    } finally {
      setApplying(false);
    }
  };

  const handleReport = async () => {
    if (!reportReason) {
      toast.error(t("jobDetail.reportSelectReason"));
      return;
    }
    setReporting(true);
    try {
      await jobsAPI.reportJob(job.id, reportReason, reportNote || undefined);
      toast.success(t("jobDetail.reportSuccess"));
      setReported(true);
      setShowReportModal(false);
    } catch (error) {
      toast.error(apiErrorDetail(error, t("jobDetail.reportFailed")));
    } finally {
      setReporting(false);
    }
  };

  const formatSalary = () => {
    if (!job.salary_min && !job.salary_max) return null;
    const min = job.salary_min?.toLocaleString("de-DE");
    const max = job.salary_max?.toLocaleString("de-DE");
    const type = t(`jobDetail.${job.salary_type || "monthly"}`);
    if (min && max) return `${min} - ${max} € ${type}`;
    if (min) return `ab ${min} € ${type}`;
    if (max) return `bis ${max} € ${type}`;
    return null;
  };

  const formatDate = (dateString: string) => {
    return new Date(dateString).toLocaleDateString("de-DE", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    });
  };

  const hasLanguageRequirements =
    (job.german_level && job.german_level !== "not_required") ||
    (job.english_level && job.english_level !== "not_required") ||
    (job.other_languages && job.other_languages.length > 0);

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Back Button */}
      <div className="max-w-6xl mx-auto px-4 py-4">
        <Link
          href="/jobs"
          className="inline-flex items-center text-gray-600 hover:text-primary-600 transition-colors group"
        >
          <ArrowLeft className="h-4 w-4 mr-2 group-hover:-translate-x-1 transition-transform" />
          {t("jobDetail.backToJobs")}
        </Link>
      </div>

      {/* Main Content - 2 Column Layout */}
      <div className="max-w-6xl mx-auto px-4 pb-8">
        <div className="grid lg:grid-cols-3 gap-8">
          {/* LEFT COLUMN - Job Content */}
          <div className="lg:col-span-2 min-w-0 space-y-6">
            {/* Job Header Card */}
            <div className="card">
              {/* Sprachauswahl - nur Sprachen mit tatsächlichem Inhalt */}
              {(() => {
                const availableLangs = getAvailableLangs();
                if (availableLangs.length <= 1) return null;
                return (
                  <div className="flex items-center gap-2 mb-4 pb-4 border-b">
                    <Globe2 className="h-5 w-5 text-indigo-600" />
                    <span className="text-sm text-gray-600 mr-2">{t("jobDetail.language")}:</span>
                    <div className="flex gap-1 p-1 bg-gray-100 rounded-lg">
                      {availableLangs.map((langCode) => {
                        const lang = JOB_LANGUAGES.find((l) => l.code === langCode);
                        if (!lang) return null;
                        return (
                          <button
                            key={langCode}
                            onClick={() => {
                              // Auf sprach-spezifischen URLs (/en/jobs/...) navigieren wir zur
                              // passenden URL, damit Inhalt, URL und Canonical konsistent bleiben.
                              // Aktuell existiert nur eine englische URL-Variante (/en/jobs/...),
                              // alle anderen Sprachen liegen unter der deutschen URL (/jobs/...).
                              if (forceLang) {
                                i18n.changeLanguage(langCode);
                                if (langCode === "en") router.push(`/en/jobs/${slug}`);
                                else router.push(`/jobs/${slug}`);
                                return;
                              }
                              setDisplayLanguage(langCode);
                              i18n.changeLanguage(langCode);
                            }}
                            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-md text-sm font-medium transition-all ${
                              displayLanguage === langCode
                                ? "bg-white text-gray-900 shadow-sm"
                                : "text-gray-600 hover:text-gray-900"
                            }`}
                          >
                            <span>{lang.flag}</span>
                            <span className="hidden sm:inline">{lang.name}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })()}

              <div className="flex items-start justify-between gap-4 mb-4">
                <h1 className="text-2xl md:text-3xl font-bold text-gray-900 min-w-0 break-words hyphens-auto">{getTranslatedText("title")}</h1>
                {/* NEU: Alle Stellenarten anzeigen (position_types Array) */}
                {(job.position_types && job.position_types.length > 0) ? (
                  <div className="flex flex-wrap gap-1.5">
                    {job.position_types.map((pt) => (
                      <span key={pt} className={`px-3 py-1 rounded-full text-xs font-semibold whitespace-nowrap border ${positionTypeColors[pt] || positionTypeColors.general}`}>
                        {posLabel(pt)}
                      </span>
                    ))}
                  </div>
                ) : job.position_type && (
                  <span className={`px-4 py-1.5 rounded-full text-sm font-semibold whitespace-nowrap border ${positionTypeColors[job.position_type] || positionTypeColors.general}`}>
                    {posLabel(job.position_type)}
                  </span>
                )}
              </div>

              {/* Extern-Badge */}
              {job.is_external && (
                <div className="flex items-center gap-2 mb-3 px-3 py-2 bg-orange-50 border border-orange-200 rounded-lg text-sm text-orange-700 font-medium">
                  <ExternalLink className="h-4 w-4" />
                  Externes Stellenangebot · Bewerbung direkt beim Arbeitgeber
                </div>
              )}

              {/* Meta Info */}
              <div className="flex flex-wrap items-center gap-4 text-gray-600 mb-6">
                <span className="flex items-center gap-1.5">
                  <Building2 className="h-5 w-5 text-gray-400" />
                  <span className="font-medium">
                    {job.is_external && job.external_employer_name
                      ? job.external_employer_name
                      : job.company.name}
                  </span>
                </span>
                {job.location && (
                  <span className="flex items-center gap-1.5">
                    <MapPin className="h-5 w-5 text-gray-400" />
                    {countryFlag(job.country)} {job.location}
                    {job.postal_code && ` (${job.postal_code})`}
                  </span>
                )}
                {job.employment_type && (
                  <span className="flex items-center gap-1.5">
                    <Briefcase className="h-5 w-5 text-gray-400" />
                    {empLabel(job.employment_type)}
                  </span>
                )}
                {job.remote_possible && (
                  <span className="flex items-center gap-1.5 text-teal-600">
                    <Globe className="h-5 w-5" />
                    {jobUi("remote")}
                  </span>
                )}
                {job.accommodation_provided && (
                  <span className="flex items-center gap-1.5 text-amber-600">
                    {jobUi("accommodation")}
                  </span>
                )}
              </div>

              {/* Description */}
              {getTranslatedText("description") && (
                <div className="prose max-w-none">
                  <h3 className="text-lg font-semibold text-gray-900 mb-2">{getLabel("description")}</h3>
                  <div dangerouslySetInnerHTML={{ __html: textToHtml(getTranslatedText("description")) }} className="text-gray-600 break-words" />
                </div>
              )}

              {/* Tasks */}
              {getTranslatedText("tasks") && (
                <div className="mt-6">
                  <h3 className="text-lg font-semibold text-gray-900 mb-2">{getLabel("tasks")}</h3>
                  <div dangerouslySetInnerHTML={{ __html: textToHtml(getTranslatedText("tasks")) }} className="text-gray-600 prose max-w-none break-words" />
                </div>
              )}

              {/* Requirements */}
              {getTranslatedText("requirements") && (
                <div className="mt-6">
                  <h3 className="text-lg font-semibold text-gray-900 mb-2">{getLabel("requirements")}</h3>
                  <div dangerouslySetInnerHTML={{ __html: textToHtml(getTranslatedText("requirements")) }} className="text-gray-600 prose max-w-none break-words" />
                </div>
              )}

              {/* Benefits */}
              {getTranslatedText("benefits") && (
                <div className="mt-6">
                  <h3 className="text-lg font-semibold text-gray-900 mb-2">{getLabel("benefits")}</h3>
                  <div dangerouslySetInnerHTML={{ __html: textToHtml(getTranslatedText("benefits")) }} className="text-gray-600 prose max-w-none break-words" />
                </div>
              )}

              {/* Address */}
              {job.address && (
                <div className="mt-6">
                  <h3 className="text-lg font-semibold text-gray-900 mb-2 flex items-center gap-2">
                    <MapPin className="h-5 w-5 text-primary-600" />
                    {getLabel("address")}
                  </h3>
                  <p className="text-gray-600">
                    {job.address}
                    {job.postal_code && <><br />{job.postal_code} </>}
                    {job.location}
                  </p>
                </div>
              )}

              {/* Language Requirements - inside main content */}
              {hasLanguageRequirements && (
                <div className="mt-6 pt-6 border-t">
                  <h3 className="text-lg font-semibold text-gray-900 mb-4 flex items-center gap-2">
                    <Languages className="h-5 w-5 text-blue-600" />
                    {getLabel("languages")}
                  </h3>
                  <div className="space-y-4">
                    {(() => {
                      type LangItem = { key: string; flag: string; label: string; level: string };
                      const buckets: Record<"required" | "desirable" | "optional", LangItem[]> = { required: [], desirable: [], optional: [] };
                      const add = (cond: boolean, imp: string | undefined, item: LangItem) => {
                        if (!cond) return;
                        const b = (imp || "required").toLowerCase();
                        (buckets[b as "required" | "desirable" | "optional"] || buckets.required).push(item);
                      };
                      add(!!job.german_level && job.german_level !== "not_required", job.german_importance, { key: "de", flag: "🇩🇪", label: t("jobDetail.german"), level: job.german_level || "" });
                      add(!!job.english_level && job.english_level !== "not_required", job.english_importance, { key: "en", flag: "🇬🇧", label: t("jobDetail.english"), level: job.english_level || "" });
                      (job.other_languages || []).forEach((lang, idx) => add(!!lang.language, lang.importance, { key: `o${idx}`, flag: "🌐", label: lang.language, level: lang.level }));

                      const sections = [
                        { imp: "required" as const, title: t("jobDetail.required"), title_cls: "text-red-600", chip_cls: "bg-red-50 border-red-100" },
                        { imp: "desirable" as const, title: t("jobDetail.desirable"), title_cls: "text-amber-600", chip_cls: "bg-amber-50 border-amber-100" },
                        { imp: "optional" as const, title: t("jobDetail.optional"), title_cls: "text-gray-500", chip_cls: "bg-gray-50 border-gray-200" },
                      ];
                      return sections.filter(s => buckets[s.imp].length > 0).map(s => (
                        <div key={s.imp}>
                          <p className={`text-xs font-semibold ${s.title_cls} uppercase tracking-wide mb-2`}>{s.title}</p>
                          <div className="flex flex-wrap gap-2">
                            {buckets[s.imp].map(item => (
                              <div key={item.key} className={`flex items-center gap-2 px-4 py-2 rounded-lg border ${s.chip_cls}`}>
                                <span className="font-medium text-gray-700">{item.flag} {item.label}</span>
                                <span className={`px-2 py-0.5 rounded-full text-xs font-medium ${languageLevelColors[item.level] || "bg-gray-100"}`}>
                                  {langLevelLabel(item.level)}
                                </span>
                              </div>
                            ))}
                          </div>
                        </div>
                      ));
                    })()}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* RIGHT COLUMN - Sidebar (order changes on mobile) */}
          <div className="flex flex-col gap-6 min-w-0">
            {/* Apply Button Card - Mobile: 3rd, Desktop: 1st */}
            <div className="card order-3 lg:order-1" id="apply">
              {job.is_external ? (
                <div className="space-y-4">
                  <div className="flex items-center gap-2 text-orange-600 font-semibold text-base">
                    <ExternalLink className="h-5 w-5" />
                    {t("jobDetail.externalJob")}
                  </div>
                  <p className="text-sm text-gray-600">{t("jobDetail.externalJobDesc")}</p>
                  {job.external_url ? (
                    <a
                      href={job.external_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      onClick={() => { try { jobsAPI.trackExternalClick(job.id); } catch {} try { trackExternalJobClick(job.id, job.title); } catch {} }}
                      className="w-full flex items-center justify-center gap-2 py-3 px-4 bg-orange-500 hover:bg-orange-600 text-white font-semibold rounded-lg transition-colors"
                    >
                      <ExternalLink className="h-4 w-4" />
                      {t("jobDetail.applyAtEmployer")}
                    </a>
                  ) : (
                    <p className="text-sm text-gray-400 italic">{t("jobDetail.noDirectLink")}</p>
                  )}
                  <p className="text-xs text-gray-400 text-center">{t("jobDetail.sourceBA")}</p>
                </div>
              ) : (
              <>
              <h3 className="text-lg font-semibold text-gray-900 mb-4">{t("jobDetail.applyNow")}</h3>
              {profileIncomplete ? (
                <div className="text-center py-4">
                  <AlertTriangle className="h-12 w-12 text-amber-500 mx-auto mb-3" />
                  <p className="text-lg font-semibold text-gray-900 mb-2">{t("jobDetail.profileIncomplete")}</p>
                  <p className="text-gray-600 text-sm mb-4">{profileError}</p>
                  <Link href="/applicant/profile" className="btn-primary w-full flex items-center justify-center gap-2 py-2">
                    {t("jobDetail.completeProfile")}
                  </Link>
                  <button
                    onClick={() => setProfileIncomplete(false)}
                    className="w-full text-gray-500 hover:text-gray-700 text-sm mt-2"
                  >
                    {t("common.back")}
                  </button>
                </div>
              ) : applied ? (
                <div className="text-center py-4">
                  <CheckCircle className="h-12 w-12 text-green-500 mx-auto mb-3" />
                  <p className="text-lg font-semibold text-gray-900 mb-2">{t("jobDetail.applicationSubmitted")}</p>
                  <p className="text-gray-600 text-sm mb-4">{t("jobDetail.trackStatus")}</p>
                  <Link href="/applicant/applications" className="btn-primary w-full flex items-center justify-center gap-2 py-2">
                    {t("jobDetail.toMyApplications")}
                  </Link>
                </div>
              ) : isAuthenticated && isApplicant ? (
                <div className="space-y-3">
                  {showApplyForm ? (
                    <>
                      <textarea
                        value={message}
                        onChange={(e) => setMessage(e.target.value)}
                        placeholder={t("jobDetail.messageOptionalPlaceholder")}
                        className="w-full p-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-primary-500 focus:border-primary-500 resize-none"
                        rows={4}
                      />
                      {myDocuments.length > 0 && (
                        <div>
                          <p className="text-sm font-medium text-gray-700 mb-2">{t("jobDetail.shareDocuments")}</p>
                          <div className="space-y-1 max-h-40 overflow-y-auto border border-gray-200 rounded-lg p-2">
                            {myDocuments.map((doc) => (
                              <label key={doc.id} className="flex items-center gap-2 cursor-pointer hover:bg-gray-50 rounded p-1">
                                <input
                                  type="checkbox"
                                  checked={selectedDocIds.includes(doc.id)}
                                  onChange={(e) => {
                                    setSelectedDocIds((prev) =>
                                      e.target.checked ? [...prev, doc.id] : prev.filter((id) => id !== doc.id)
                                    );
                                  }}
                                  className="accent-primary-600"
                                />
                                <span className="text-sm text-gray-700 truncate">
                                  {doc.type_label || doc.document_type}: {doc.file_name || doc.original_name}
                                </span>
                              </label>
                            ))}
                          </div>
                        </div>
                      )}
                      {((job.country || "DE").toUpperCase() === "AT" || (job.country || "DE").toUpperCase() === "CH") && (
                        <div className="border border-amber-200 bg-amber-50 rounded-lg p-3">
                          <p className="text-sm font-medium text-gray-800 mb-2">
                            {t("jobDetail.workAuthQuestion", { country: (job.country || "DE").toUpperCase() === "AT" ? t("jobDetail.countryAT") : t("jobDetail.countryCH") })}
                          </p>
                          <div className="flex gap-2">
                            <button type="button" onClick={() => setApplyWorkAuthorized(true)} className={`px-4 py-1.5 rounded-lg border-2 text-sm font-medium ${applyWorkAuthorized === true ? "border-green-500 bg-green-50 text-green-700" : "border-gray-200 bg-white text-gray-600"}`}>{t("common.yes")}</button>
                            <button type="button" onClick={() => setApplyWorkAuthorized(false)} className={`px-4 py-1.5 rounded-lg border-2 text-sm font-medium ${applyWorkAuthorized === false ? "border-amber-500 bg-amber-100 text-amber-800" : "border-gray-200 bg-white text-gray-600"}`}>{t("common.no")}</button>
                          </div>
                          {applyWorkAuthorized === false && (
                            <label className="flex items-center gap-2 mt-3 cursor-pointer text-sm text-gray-700">
                              <input type="checkbox" checked={applyNeedsSupport} onChange={(e) => setApplyNeedsSupport(e.target.checked)} className="accent-primary-600" />
                              {t("jobDetail.needEmployerSupport")}
                            </label>
                          )}
                        </div>
                      )}
                      <button
                        onClick={handleApply}
                        disabled={applying}
                        className="btn-primary w-full flex items-center justify-center gap-2 py-3 disabled:opacity-50"
                      >
                        {applying ? (
                          <>
                            <Loader2 className="h-4 w-4 animate-spin" />
                            {t("jobDetail.sending")}
                          </>
                        ) : (
                          <>
                            <Send className="h-4 w-4" />
                            {t("jobDetail.submitApplication")}
                          </>
                        )}
                      </button>
                      <button
                        onClick={() => setShowApplyForm(false)}
                        className="w-full text-gray-500 hover:text-gray-700 text-sm"
                      >
                        {t("common.cancel")}
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        onClick={() => setShowApplyForm(true)}
                        className="btn-primary w-full flex items-center justify-center gap-2 py-3"
                      >
                        <Send className="h-4 w-4" />
                        {t("jobDetail.applyNow")}
                      </button>
                      <button
                        onClick={() => { setLiked(!liked); try { trackJobLike(job.id, job.title, !liked); } catch {} }}
                        className={`w-full flex items-center justify-center gap-2 py-2 px-4 rounded-lg font-medium transition-all ${
                          liked ? "bg-red-100 text-red-700 border-2 border-red-300" : "bg-gray-100 text-gray-700 hover:bg-gray-200"
                        }`}
                      >
                        <Heart className={`h-4 w-4 ${liked ? "fill-red-500" : ""}`} />
                        {liked ? t("jobDetail.remembered") : t("jobDetail.remember")}
                      </button>
                    </>
                  )}
                </div>
              ) : (
                <div className="space-y-3">
                  <Link href="/login" className="btn-primary w-full flex items-center justify-center gap-2 py-3">
                    {t("jobDetail.loginAndApply")}
                  </Link>
                  <p className="text-sm text-gray-500 text-center">
                    <Link href="/register" className="text-primary-600 hover:underline font-medium">{t("jobDetail.registerNow")}</Link>{" "}{t("jobDetail.applyNote")}
                  </p>
                </div>
              )}
              </>
              )}
            </div>

            {/* Company Profile Card - Mobile: 2nd, Desktop: 2nd */}
            {job.is_external ? (
              <div className="card order-2 lg:order-2">
                <h3 className="text-lg font-semibold text-gray-900 mb-4">{t("jobDetail.employer")}</h3>
                <div className="flex items-start gap-4">
                  <div className="w-16 h-16 rounded-lg bg-orange-100 flex items-center justify-center flex-shrink-0">
                    <Building2 className="h-8 w-8 text-orange-500" />
                  </div>
                  <div>
                    <p className="font-semibold text-gray-900 text-lg">
                      {job.external_employer_name || t("jobDetail.employer")}
                    </p>
                    {job.location && (
                      <p className="text-gray-600 flex items-center gap-1 mt-1">
                        <MapPin className="h-4 w-4" />
                        {job.location}
                      </p>
                    )}
                    <p className="text-xs text-gray-400 mt-2 flex items-center gap-1">
                      <ExternalLink className="h-3 w-3" />
                      {t("jobDetail.sourceBA")}
                    </p>
                  </div>
                </div>
              </div>
            ) : (
            <Link href={`/companies/${job.company.id}`} className="card block hover:shadow-lg hover:border-primary-300 transition-all cursor-pointer group order-2 lg:order-2">
              <h3 className="text-lg font-semibold text-gray-900 mb-4 flex items-center justify-between">
                {t("jobDetail.aboutCompany")}
                <ExternalLink className="h-4 w-4 text-gray-400 group-hover:text-primary-600 transition-colors" />
              </h3>
              <div className="flex items-start gap-4">
                {job.company.logo_url ? (
                  <img src={resolveFileUrl(job.company.logo_url)} alt={job.company.name} className="w-16 h-16 rounded-lg object-contain bg-gray-100 p-2" />
                ) : (
                  <div className="w-16 h-16 rounded-lg bg-primary-100 flex items-center justify-center">
                    <Building2 className="h-8 w-8 text-primary-600" />
                  </div>
                )}
                <div>
                  <p className="font-semibold text-gray-900 text-lg group-hover:text-primary-600 transition-colors">{job.company.name}</p>
                  {job.company.industry && <p className="text-primary-600 font-medium">{job.company.industry}</p>}
                  {job.company.city && (
                    <p className="text-gray-600 flex items-center gap-1 mt-1">
                      <MapPin className="h-4 w-4" />
                      {job.company.city}{job.company.country && `, ${job.company.country}`}
                    </p>
                  )}
                </div>
              </div>
            </Link>
            )}

            {/* Details Card - Mobile: 1st, Desktop: 3rd */}
            <div className="card order-1 lg:order-3">
              <h3 className="text-lg font-semibold text-gray-900 mb-4">{t("jobDetail.details")}</h3>
              <div className="space-y-4">
                {(job.salary_min || job.salary_max) && (
                  <div className="flex items-center gap-3">
                    <div className="p-2 bg-green-100 rounded-lg"><Euro className="h-5 w-5 text-green-600" /></div>
                    <div>
                      <p className="text-sm text-gray-500">{t("jobDetail.salary")}</p>
                      <p className="font-semibold text-gray-900">{formatSalary()}</p>
                    </div>
                  </div>
                )}
                {job.start_date && (
                  <div className="flex items-center gap-3">
                    <div className="p-2 bg-blue-100 rounded-lg"><Calendar className="h-5 w-5 text-blue-600" /></div>
                    <div>
                      <p className="text-sm text-gray-500">{t("jobDetail.startDate")}</p>
                      <p className="font-semibold text-gray-900">{formatDate(job.start_date)}</p>
                    </div>
                  </div>
                )}
                {job.end_date && (
                  <div className="flex items-center gap-3">
                    <div className="p-2 bg-orange-100 rounded-lg"><Clock className="h-5 w-5 text-orange-600" /></div>
                    <div>
                      <p className="text-sm text-gray-500">{t("jobDetail.endDate")}</p>
                      <p className="font-semibold text-gray-900">{formatDate(job.end_date)}</p>
                    </div>
                  </div>
                )}
                <div className="flex items-center gap-3">
                  <div className="p-2 bg-gray-100 rounded-lg"><Calendar className="h-5 w-5 text-gray-600" /></div>
                  <div>
                    <p className="text-sm text-gray-500">{t("jobDetail.publishedAt")}</p>
                    <p className="font-semibold text-gray-900">{formatDate(job.published_at || job.created_at)}</p>
                  </div>
                </div>
              </div>
            </div>

            {/* IJP Service Card - Mobile: 5th (last), Desktop: 4th */}
            <div className="card bg-gradient-to-br from-primary-50 to-blue-50 border-2 border-primary-200 order-5 lg:order-4">
              <div className="flex items-center gap-3 mb-3">
                <div className="p-2 bg-primary-600 rounded-lg"><ClipboardList className="h-6 w-6 text-white" /></div>
                <h3 className="text-lg font-semibold text-gray-900">{t("jobDetail.ijpService")}</h3>
              </div>
              <p className="text-gray-600 text-sm mb-4">{t("jobDetail.ijpServiceDesc")}</p>
              <Link href="/applicant/ijp-auftrag" className="btn-primary w-full flex items-center justify-center gap-2">
                <ClipboardList className="h-4 w-4" />
                {t("jobDetail.ijpServiceButton")}
              </Link>
            </div>

            {/* Contact Person Card - Mobile: 4th, Desktop: 5th */}
            {(job.contact_person || job.contact_email || job.contact_phone) && (
              <div className="card border-l-4 border-l-green-500 order-4 lg:order-5">
                <h3 className="text-lg font-semibold text-gray-900 mb-4 flex items-center gap-2">
                  <User className="h-5 w-5 text-green-600" />
                  {t("jobDetail.contactPerson")}
                </h3>
                <div className="space-y-3">
                  {job.contact_person && <p className="font-semibold text-gray-900">{job.contact_person}</p>}
                  {job.contact_phone && (
                    <a 
                      href={`tel:${job.contact_phone}`} 
                      className="flex items-center gap-2 text-gray-600 hover:text-primary-600"
                      onClick={() => { try { jobsAPI.trackContactClick(job.id, "phone"); } catch {} trackJobContactClick(job.id, job.title, "phone", job.company?.name); }}
                    >
                      <Phone className="h-4 w-4" />{job.contact_phone}
                    </a>
                  )}
                  {job.contact_email && (
                    <a 
                      href={`mailto:${job.contact_email}`} 
                      className="flex items-center gap-2 text-gray-600 hover:text-primary-600"
                      onClick={() => { try { jobsAPI.trackContactClick(job.id, "email"); } catch {} trackJobContactClick(job.id, job.title, "email", job.company?.name); }}
                    >
                      <Mail className="h-4 w-4" />{job.contact_email}
                    </a>
                  )}
                </div>
              </div>
            )}

          </div>

        </div>

        {/* Stelle melden – außerhalb des Grids, echte Zentrierung */}
        <div className="mt-6 flex justify-center">
          {reported ? (
            <p className="text-sm text-gray-400 flex items-center gap-1.5">
              <Flag className="h-4 w-4" /> Stelle wurde gemeldet – Danke!
            </p>
          ) : (
            <button
              onClick={() => {
                if (!isAuthenticated) {
                  router.push("/login");
                  return;
                }
                setShowReportModal(true);
              }}
              className="flex items-center gap-2 px-4 py-2 rounded-lg border border-gray-200 text-gray-500 hover:border-red-300 hover:text-red-600 hover:bg-red-50 transition-colors text-sm font-medium"
            >
              <Flag className="h-4 w-4" />
              Stelle melden
            </button>
          )}
        </div>
      </div>

      {/* Report Modal */}
      {showReportModal && (
        <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
          <div className="bg-white rounded-xl p-6 max-w-sm w-full shadow-xl">
            <h3 className="text-lg font-bold text-gray-900 mb-1 flex items-center gap-2">
              <Flag className="h-5 w-5 text-red-500" />
              Stelle melden
            </h3>
            <p className="text-sm text-gray-500 mb-4">Was stimmt mit dieser Stelle nicht?</p>

            <div className="space-y-2 mb-4">
              {[
                { value: "not_relevant", label: "Nicht relevant für mich" },
                { value: "misleading", label: "Irreführende Beschreibung" },
                { value: "duplicate", label: "Doppelte Stelle" },
                { value: "spam", label: "Spam / Fake" },
                { value: "inappropriate", label: "Unangemessener Inhalt" },
                { value: "other", label: "Sonstiges" },
              ].map((r) => (
                <label key={r.value} className="flex items-center gap-2 cursor-pointer">
                  <input
                    type="radio"
                    name="report_reason"
                    value={r.value}
                    checked={reportReason === r.value}
                    onChange={() => setReportReason(r.value)}
                    className="accent-red-500"
                  />
                  <span className="text-sm text-gray-700">{r.label}</span>
                </label>
              ))}
            </div>

            <textarea
              value={reportNote}
              onChange={(e) => setReportNote(e.target.value)}
              placeholder="Optionale Anmerkung..."
              rows={2}
              className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm mb-4 focus:outline-none focus:ring-2 focus:ring-red-300"
            />

            <div className="flex gap-3">
              <button
                onClick={() => setShowReportModal(false)}
                className="flex-1 py-2 border border-gray-300 rounded-lg hover:bg-gray-50 text-sm"
              >
                Abbrechen
              </button>
              <button
                onClick={handleReport}
                disabled={reporting || !reportReason}
                className="flex-1 py-2 bg-red-600 hover:bg-red-700 disabled:bg-gray-300 text-white rounded-lg font-medium text-sm flex items-center justify-center gap-1"
              >
                {reporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Flag className="h-4 w-4" />}
                Melden
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
