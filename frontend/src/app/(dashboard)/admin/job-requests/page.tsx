"use client";

import { apiErrorDetail } from "@/lib/errors";
import { useState, useEffect, useRef } from 'react';
import { jobRequestsAPI, adminAPI, adminPartnerLinksAPI, contractsAPI, ijpAPI, betriebAccessAPI, documentsAPI } from '@/lib/api';
import toast from 'react-hot-toast';
import {
  ClipboardList, User, Search, Download, ChevronDown, Eye,
  ArrowUp, ArrowDown, ArrowUpDown,
  Phone, Mail, MapPin, FileText, X, Loader2, Calendar,
  GraduationCap, Shield, CheckCircle, Filter, Users, FileSignature, Upload, Building2, EyeOff
} from 'lucide-react';

const positionTypeLabels: Record<string, string> = {
  studentenferienjob: 'Studentenferienjob',
  saisonjob: 'Saisonjob (8 Monate)',
  fachkraft: 'Fachkraft',
  ausbildung: 'Ausbildung'
};

// Lesbare Labels für Dokument-Typen (document_type-Enum -> Deutsch)
const DOC_TYPE_LABELS: Record<string, string> = {
  passport: 'Reisepass',
  cv: 'Lebenslauf',
  photo: 'Bewerbungsfoto',
  enrollment_cert: 'Immatrikulationsbescheinigung',
  enrollment_trans: 'Immatrikulation (Übersetzung)',
  ba_declaration: 'Erklärung zur Immatrikulation (BA)',
  language_cert: 'Sprachzertifikat',
  diploma: 'Studienzeugnis/Abschluss',
  school_cert: 'Schulzeugnis',
  work_reference: 'Arbeitszeugnis',
  visa: 'Visum',
  cover_letter: 'Anschreiben',
  other: 'Sonstiges',
};

const statusColors: Record<string, string> = {
  yellow: 'bg-yellow-100 text-yellow-800 border-yellow-200',
  blue: 'bg-blue-100 text-blue-800 border-blue-200',
  green: 'bg-green-100 text-green-800 border-green-200',
  red: 'bg-red-100 text-red-800 border-red-200',
  purple: 'bg-purple-100 text-purple-800 border-purple-200',
  indigo: 'bg-indigo-100 text-indigo-800 border-indigo-200',
  orange: 'bg-orange-100 text-orange-800 border-orange-200',
  gray: 'bg-gray-100 text-gray-800 border-gray-200',
};

interface JobRequest {
  id: number;
  applicant_id: number;
  applicant_name: string;
  applicant_email: string;
  applicant_phone?: string;
  gender?: string | null;
  gender_label?: string | null;
  nationality?: string | null;
  nationality_label?: string | null;
  german_level?: string | null;
  german_level_label?: string | null;
  semester_break_start?: string | null;
  semester_break_end?: string | null;
  position_type: string;
  status: string;
  status_label: string;
  status_color: string;
  public_status?: string | null;
  public_status_label?: string | null;
  preferred_location?: string;
  notes?: string;
  admin_notes?: string;
  document_count: number;
  privacy_consent: boolean;
  privacy_consent_date?: string;
  invite_source?: string;
  invite_source_country?: string;
  assigned_betrieb_name?: string | null;
  partner_employer_wish?: string | null;
  created_at: string;
  updated_at?: string;
}

interface StatusOption {
  value: string;
  label: string;
  color: string;
  is_internal?: boolean;
}

interface Document {
  id: number;
  original_name: string;
  document_type: string;
  shared_with_betrieb: boolean;
  shared_with_partner?: boolean;
}

export default function AdminJobRequests() {
  const [requests, setRequests] = useState<JobRequest[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [statusFilter, setStatusFilter] = useState('');
  const [positionTypeFilter, setPositionTypeFilter] = useState('');
  // Geschlecht / Nationalität / Deutschkenntnisse (Filter + Sortierung)
  const [genderFilter, setGenderFilter] = useState('');
  const [nationalityFilter, setNationalityFilter] = useState('');
  const [germanFilter, setGermanFilter] = useState('');
  const [betriebFilter, setBetriebFilter] = useState('');
  const [sort, setSort] = useState('');
  const [nationalities, setNationalities] = useState<{ value: string; label: string }[]>([]);

  // Partner-Filter: Mehrfachauswahl mit Modus „nur diese" (include) oder „ausschließen" (exclude).
  const [partnerMode, setPartnerMode] = useState<'include' | 'exclude'>('include');
  const [partnerSel, setPartnerSel] = useState<string[]>([]);
  const [partnerDropdownOpen, setPartnerDropdownOpen] = useState(false);
  const partnerDropdownRef = useRef<HTMLDivElement>(null);
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [inviteSources, setInviteSources] = useState<string[]>([]);
  const [partnerLinks, setPartnerLinks] = useState<{ name: string; partner_source: string }[]>([]);
  const [sourceEdit, setSourceEdit] = useState('');
  const [savingSource, setSavingSource] = useState(false);

  // Arbeitgeber-Zuteilung (CRM-Betriebe)
  const [betriebe, setBetriebe] = useState<{ id: number; name: string }[]>([]);
  const [assigningBetrieb, setAssigningBetrieb] = useState(false);
  const [savingWorkedBefore, setSavingWorkedBefore] = useState(false);

  // Verträge
  const [contractTemplates, setContractTemplates] = useState<{ id: number; name: string }[]>([]);
  const [contract, setContract] = useState<any>(null);
  const [selectedTemplateId, setSelectedTemplateId] = useState('');
  const [sendingContract, setSendingContract] = useState(false);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const limit = 50;

  // Status-Optionen vom Backend
  const [statusOptions, setStatusOptions] = useState<StatusOption[]>([]);
  
  // Detail Modal
  const [selectedRequest, setSelectedRequest] = useState<number | null>(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [requestDetails, setRequestDetails] = useState<any>(null);

  // Dokument für die zugeteilte Firma freigeben/verbergen (Betrieb-Portal)
  const toggleDocShare = async (doc: Document) => {
    const next = !doc.shared_with_betrieb;
    const apply = (val: boolean) => setRequestDetails((prev: any) => prev ? {
      ...prev,
      documents: prev.documents.map((d: Document) => d.id === doc.id ? { ...d, shared_with_betrieb: val } : d),
    } : prev);
    apply(next);
    try {
      await betriebAccessAPI.setDocShare(doc.id, next);
    } catch {
      apply(!next);
      toast.error('Freigabe fehlgeschlagen');
    }
  };

  // Bestehendes Dokument nachträglich „an den Partner" schalten (im Partner-Portal sichtbar)
  const toggleDocPartnerShare = async (doc: Document) => {
    const next = !doc.shared_with_partner;
    const apply = (val: boolean) => setRequestDetails((prev: any) => prev ? {
      ...prev,
      documents: prev.documents.map((d: Document) => d.id === doc.id ? { ...d, shared_with_partner: val } : d),
    } : prev);
    apply(next);
    try {
      await betriebAccessAPI.setPartnerShare(doc.id, next);
      toast.success(next ? 'Für den Partner freigegeben' : 'Partner-Freigabe entfernt');
    } catch {
      apply(!next);
      toast.error('Partner-Freigabe fehlgeschlagen');
    }
  };

  // Alle Dokumente auf einmal freigeben / verbergen
  const [bulkSharing, setBulkSharing] = useState(false);
  const setAllDocShare = async (share: boolean) => {
    const docs: Document[] = requestDetails?.documents || [];
    if (docs.length === 0) return;
    setBulkSharing(true);
    // Optimistisch alle setzen
    setRequestDetails((prev: any) => prev ? {
      ...prev,
      documents: prev.documents.map((d: Document) => ({ ...d, shared_with_betrieb: share })),
    } : prev);
    try {
      await Promise.all(docs.map((d) => betriebAccessAPI.setDocShare(d.id, share)));
      toast.success(share ? 'Alle Unterlagen freigegeben' : 'Alle Unterlagen verborgen');
    } catch {
      if (selectedRequest) loadRequestDetails(selectedRequest);
      toast.error('Massen-Freigabe fehlgeschlagen');
    } finally {
      setBulkSharing(false);
    }
  };

  // Alle Dokumente auf einmal an den Partner freigeben / verbergen
  const [bulkPartnerSharing, setBulkPartnerSharing] = useState(false);
  const setAllDocPartnerShare = async (share: boolean) => {
    const docs: Document[] = requestDetails?.documents || [];
    if (docs.length === 0) return;
    setBulkPartnerSharing(true);
    // Optimistisch alle setzen
    setRequestDetails((prev: any) => prev ? {
      ...prev,
      documents: prev.documents.map((d: Document) => ({ ...d, shared_with_partner: share })),
    } : prev);
    try {
      await Promise.all(docs.map((d) => betriebAccessAPI.setPartnerShare(d.id, share)));
      toast.success(share ? 'Alle Unterlagen an den Partner freigegeben' : 'Alle Partner-Freigaben entfernt');
    } catch {
      if (selectedRequest) loadRequestDetails(selectedRequest);
      toast.error('Massen-Freigabe an den Partner fehlgeschlagen');
    } finally {
      setBulkPartnerSharing(false);
    }
  };

  // Status ändern
  const [changingStatus, setChangingStatus] = useState(false);
  const [newStatus, setNewStatus] = useState('');
  const [newPublicStatus, setNewPublicStatus] = useState<string>('');
  const [adminNotes, setAdminNotes] = useState('');
  const [matchedCompanyName, setMatchedCompanyName] = useState('');
  const [matchedJobTitle, setMatchedJobTitle] = useState('');
  const [interviewDate, setInterviewDate] = useState('');
  const [interviewLink, setInterviewLink] = useState('');
  const [contractDate, setContractDate] = useState('');
  const [travelDate, setTravelDate] = useState('');
  // Unterlagen nachfordern
  const [showReqDocs, setShowReqDocs] = useState(false);
  const [reqDocsTypes, setReqDocsTypes] = useState<string[]>([]);
  const [reqDocsMessage, setReqDocsMessage] = useState('');
  const [sendingReqDocs, setSendingReqDocs] = useState(false);
  // Dokument(e) an Studenten senden (z.B. Arbeitsvertrag, Arbeitsgenehmigung)
  const [showSendDoc, setShowSendDoc] = useState(false);
  const [sendDocLabel, setSendDocLabel] = useState('Arbeitsgenehmigung');
  const [sendDocFiles, setSendDocFiles] = useState<File[]>([]);
  const [sendingDoc, setSendingDoc] = useState(false);
  // Routing: an wen geht dieser Upload? ('partner' | 'student'). Standard = effektiver Wert.
  const [sendDocRecipient, setSendDocRecipient] = useState<'partner' | 'student'>('student');
  const [savingRouting, setSavingRouting] = useState(false);

  // Beim Laden eines Auftrags das Routing auf den effektiven Standard setzen.
  useEffect(() => {
    const eff = requestDetails?.doc_routing?.effective_doc_recipient;
    if (eff === 'partner' || eff === 'student') setSendDocRecipient(eff);
  }, [requestDetails?.request?.id, requestDetails?.doc_routing?.effective_doc_recipient]);

  const handleSendDocuments = async () => {
    if (!selectedRequest) return;
    const label = sendDocLabel.trim() || 'Dokument';
    if (sendDocFiles.length === 0) {
      toast.error('Bitte mindestens eine PDF-Datei auswählen');
      return;
    }
    const hasPartner = !!requestDetails?.doc_routing?.has_partner;
    const recipient = hasPartner ? sendDocRecipient : 'student';
    setSendingDoc(true);
    try {
      const r = await jobRequestsAPI.sendDocuments(selectedRequest, sendDocFiles, label, recipient);
      if (r.data.recipient === 'partner') {
        toast.success(`${r.data.count} Dokument(e) für Partner „${r.data.partner_name}" bereitgestellt`);
      } else {
        toast.success(`${r.data.count} Dokument(e) gesendet & Student benachrichtigt`);
      }
      setShowSendDoc(false);
      setSendDocFiles([]);
      loadRequestDetails(selectedRequest);
    } catch (err) {
      toast.error(apiErrorDetail(err, 'Senden fehlgeschlagen'));
    } finally {
      setSendingDoc(false);
    }
  };

  // Pro Student festlegen, wohin künftige Unterlagen standardmäßig gehen.
  const setStudentRouting = async (val: 'partner' | 'student' | 'default') => {
    if (!selectedRequest) return;
    setSavingRouting(true);
    try {
      const r = await jobRequestsAPI.setDocumentRecipient(selectedRequest, val);
      setRequestDetails((prev: any) => prev ? {
        ...prev,
        doc_routing: {
          ...prev.doc_routing,
          documents_recipient: r.data.documents_recipient,
          effective_doc_recipient: r.data.effective,
        },
      } : prev);
      if (r.data.effective === 'partner' || r.data.effective === 'student') setSendDocRecipient(r.data.effective);
      toast.success('Standard für diesen Studenten gespeichert');
    } catch {
      toast.error('Speichern fehlgeschlagen');
    } finally {
      setSavingRouting(false);
    }
  };

  const DOC_OPTIONS = ['Reisepass', 'Lebenslauf', 'Immatrikulationsbescheinigung', 'Immatrikulationsbescheinigung (Übersetzung)', 'Passfoto', 'Sprachzertifikat', 'BA-Erklärung', 'Sonstiges'];

  const sendRequestDocuments = async () => {
    if (!selectedRequest) return;
    if (reqDocsTypes.length === 0 && !reqDocsMessage.trim()) {
      toast.error('Bitte Unterlagen auswählen oder eine Nachricht angeben');
      return;
    }
    setSendingReqDocs(true);
    try {
      await jobRequestsAPI.requestDocuments(selectedRequest, { document_types: reqDocsTypes, message: reqDocsMessage.trim() || null });
      toast.success('Unterlagen-Anforderung an den Studenten gesendet');
      setShowReqDocs(false);
      setReqDocsTypes([]);
      setReqDocsMessage('');
    } catch (e) {
      toast.error(apiErrorDetail(e, 'Konnte nicht gesendet werden'));
    } finally {
      setSendingReqDocs(false);
    }
  };

  const loadBetriebe = async () => {
    try {
      const response = await ijpAPI.getBetriebe();
      setBetriebe(response.data || []);
    } catch (error) {
      console.error('Fehler beim Laden der Betriebe');
    }
  };

  const handleAssignBetrieb = async (betriebId: string) => {
    if (!selectedRequest) return;
    setAssigningBetrieb(true);
    try {
      const res = await jobRequestsAPI.assignBetrieb(selectedRequest, betriebId ? Number(betriebId) : null);
      setRequestDetails((prev: any) => ({
        ...prev,
        request: {
          ...prev.request,
          assigned_betrieb_id: res.data.assigned_betrieb_id,
          assigned_betrieb_name: res.data.assigned_betrieb_name,
        },
      }));
      toast.success(betriebId ? 'Arbeitgeber zugeteilt' : 'Zuteilung entfernt');
    } catch {
      toast.error('Fehler beim Zuteilen');
    } finally {
      setAssigningBetrieb(false);
    }
  };

  const handleWorkedBefore = async (worked: boolean) => {
    if (!selectedRequest) return;
    setSavingWorkedBefore(true);
    try {
      await jobRequestsAPI.setWorkedBefore(selectedRequest, worked);
      setRequestDetails((prev: any) => ({
        ...prev,
        request: { ...prev.request, worked_at_employer_before: worked },
      }));
    } catch {
      toast.error('Fehler beim Speichern');
    } finally {
      setSavingWorkedBefore(false);
    }
  };

  const loadPartnerLinks = async () => {
    try {
      const response = await adminPartnerLinksAPI.list();
      setPartnerLinks(response.data.links || []);
    } catch (error) {
      console.error('Fehler beim Laden der Partner-Links');
    }
  };

  const loadContractTemplates = async () => {
    try {
      const response = await contractsAPI.listTemplates();
      setContractTemplates(response.data || []);
    } catch (error) {
      console.error('Fehler beim Laden der Vertragsvorlagen');
    }
  };

  const blobDownload = (data: BlobPart, filename: string) => {
    const url = window.URL.createObjectURL(new Blob([data]));
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', filename);
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  };

  const loadRequests = async () => {
    setLoading(true);
    try {
      const params = {
        skip: page * limit,
        limit,
        ...(statusFilter && { status_filter: statusFilter }),
        ...(positionTypeFilter && { position_type: positionTypeFilter }),
        ...(partnerSel.length > 0 && partnerMode === 'include' && { invite_sources: partnerSel }),
        ...(partnerSel.length > 0 && partnerMode === 'exclude' && { exclude_sources: partnerSel }),
        ...(genderFilter && { gender: genderFilter }),
        ...(nationalityFilter && { nationality: nationalityFilter }),
        ...(germanFilter && { german_level: germanFilter }),
        ...(betriebFilter && { betrieb_id: betriebFilter }),
        ...(sort && { sort }),
        ...(dateFrom && { date_from: dateFrom }),
        ...(dateTo && { date_to: dateTo }),
        ...(search && { search })
      };
      const response = await jobRequestsAPI.listRequests(params);
      setRequests(response.data.requests);
      setTotal(response.data.total);
    } catch (error) {
      toast.error('Fehler beim Laden der Aufträge');
    } finally {
      setLoading(false);
    }
  };

  const handleSendContract = async () => {
    if (!selectedRequest || !selectedTemplateId) return;
    setSendingContract(true);
    try {
      await contractsAPI.send(selectedRequest, Number(selectedTemplateId));
      toast.success('Vertrag erstellt und an den Bewerber gesendet');
      const r = await contractsAPI.getForRequest(selectedRequest);
      setContract(r.data.contract);
      setSelectedTemplateId('');
      loadRequests();
    } catch (error) {
      toast.error(apiErrorDetail(error, 'Vertrag konnte nicht gesendet werden'));
    } finally {
      setSendingContract(false);
    }
  };

  const handleDownloadContract = async (kind: 'generated' | 'signed') => {
    if (!contract) return;
    try {
      const res = kind === 'generated'
        ? await contractsAPI.downloadGenerated(contract.id)
        : await contractsAPI.downloadSigned(contract.id);
      const fallback = kind === 'generated' ? contract.generated_filename : (contract.signed_filename || 'unterschrieben.pdf');
      blobDownload(res.data, fallback);
    } catch {
      toast.error('Download fehlgeschlagen');
    }
  };

  useEffect(() => {
    loadRequests();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter, positionTypeFilter, partnerMode, partnerSel, genderFilter, nationalityFilter, germanFilter, betriebFilter, sort, dateFrom, dateTo, page]);

  // Partner-Dropdown bei Klick außerhalb schließen.
  useEffect(() => {
    if (!partnerDropdownOpen) return;
    const onClick = (e: MouseEvent) => {
      if (partnerDropdownRef.current && !partnerDropdownRef.current.contains(e.target as Node)) {
        setPartnerDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', onClick);
    return () => document.removeEventListener('mousedown', onClick);
  }, [partnerDropdownOpen]);

  const loadStatusOptions = async () => {
    try {
      const response = await jobRequestsAPI.getStatusOptions();
      setStatusOptions(response.data.statuses);
    } catch (error) {
      console.error('Fehler beim Laden der Status-Optionen');
    }
  };

  const loadNationalities = async () => {
    try {
      const response = await jobRequestsAPI.getNationalities();
      setNationalities(response.data.nationalities || []);
    } catch (error) {
      console.error('Fehler beim Laden der Nationalitäten');
    }
  };

  const loadInviteSources = async () => {
    try {
      const response = await jobRequestsAPI.getInviteSources();
      setInviteSources(response.data.sources);
    } catch (error) {
      console.error('Fehler beim Laden der Partner');
    }
  };

  useEffect(() => {
    loadStatusOptions();
    loadInviteSources();
    loadNationalities();
    loadPartnerLinks();
    loadContractTemplates();
    loadBetriebe();
  }, []);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(0);
    loadRequests();
  };

  const loadRequestDetails = async (reqId: number) => {
    setDetailsLoading(true);
    setSelectedRequest(reqId);
    try {
      const response = await jobRequestsAPI.getRequestDetails(reqId);
      setRequestDetails(response.data);
      setSourceEdit(response.data.applicant?.invite_source || '');
      setSelectedTemplateId('');
      try {
        const c = await contractsAPI.getForRequest(reqId);
        setContract(c.data.contract);
      } catch { setContract(null); }
      setNewStatus(response.data.request.status);
      setNewPublicStatus(response.data.request.public_status || '');
      setAdminNotes(response.data.request.admin_notes || '');
      setMatchedCompanyName(response.data.request.matched_company_name || '');
      setMatchedJobTitle(response.data.request.matched_job_title || '');
      setInterviewDate(response.data.request.interview_date ? response.data.request.interview_date.split('T')[0] : '');
      setInterviewLink(response.data.request.interview_link || '');
      setContractDate(response.data.request.contract_date ? response.data.request.contract_date.split('T')[0] : '');
      setTravelDate(response.data.request.travel_date ? response.data.request.travel_date.split('T')[0] : '');
    } catch (error) {
      toast.error('Fehler beim Laden der Details');
      setSelectedRequest(null);
    } finally {
      setDetailsLoading(false);
    }
  };

  const handleSaveSource = async () => {
    if (!requestDetails?.applicant?.id) return;
    setSavingSource(true);
    try {
      await adminAPI.updateApplicantSource(requestDetails.applicant.id, sourceEdit || null);
      toast.success(sourceEdit ? `Quelle gesetzt: ${sourceEdit}` : 'Auf "direkt" gesetzt');
      setRequestDetails((prev: any) => ({
        ...prev,
        applicant: { ...prev.applicant, invite_source: sourceEdit || null },
      }));
      loadRequests();
      loadInviteSources();
    } catch (error) {
      toast.error('Fehler beim Speichern der Quelle');
    } finally {
      setSavingSource(false);
    }
  };

  const handleStatusChange = async () => {
    if (!newStatus) return;
    
    setChangingStatus(true);
    try {
      const isInternal = statusOptions.find(s => s.value === newStatus)?.is_internal;
      await jobRequestsAPI.updateStatus(selectedRequest, {
        status: newStatus,
        public_status: newPublicStatus || null,
        clear_public_status: isInternal && !newPublicStatus,
        admin_notes: adminNotes,
        matched_company_name: matchedCompanyName || null,
        matched_job_title: matchedJobTitle || null,
        interview_date: interviewDate || null,
        interview_link: interviewLink || null,
        contract_date: contractDate || null,
        travel_date: travelDate || null
      });
      if (isInternal && newPublicStatus) {
        toast.success('Status aktualisiert – Bewerber sieht öffentlichen Status, E-Mail gesendet');
      } else if (isInternal) {
        toast.success('Status aktualisiert (intern – keine E-Mail an Bewerber)');
      } else {
        toast.success('Status aktualisiert – E-Mail wurde gesendet');
      }
      loadRequests();
      if (selectedRequest) loadRequestDetails(selectedRequest);
    } catch (error) {
      toast.error('Fehler beim Aktualisieren');
    } finally {
      setChangingStatus(false);
    }
  };

  const handleExportCSV = async () => {
    try {
      const params = {
        ...(statusFilter && { status_filter: statusFilter }),
        ...(positionTypeFilter && { position_type: positionTypeFilter }),
        ...(betriebFilter && { betrieb_id: betriebFilter })
      };
      const response = await jobRequestsAPI.exportCSV(params);
      
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `ijp_auftraege_${new Date().toISOString().split('T')[0]}.csv`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      
      toast.success('CSV exportiert');
    } catch (error) {
      toast.error('Fehler beim Export');
    }
  };

  const [downloadingDocId, setDownloadingDocId] = useState<number | null>(null);
  const handleDownloadSingleDocument = async (doc: Document) => {
    setDownloadingDocId(doc.id);
    try {
      const res = await documentsAPI.download(doc.id);
      blobDownload(res.data, doc.original_name || `dokument_${doc.id}`);
    } catch {
      toast.error('Download fehlgeschlagen');
    } finally {
      setDownloadingDocId(null);
    }
  };

  const handleDownloadDocuments = async (requestId: number, applicantName: string) => {
    try {
      const response = await jobRequestsAPI.downloadDocuments(requestId);
      
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `dokumente_auftrag_${requestId}_${applicantName.replace(/\s/g, '_')}.zip`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      
      toast.success('Dokumente heruntergeladen');
    } catch (error) {
      toast.error('Fehler beim Download');
    }
  };

  const formatDate = (dateString: string | null | undefined) => {
    if (!dateString) return '-';
    return new Date(dateString).toLocaleDateString('de-DE', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric'
    });
  };

  const formatDateTime = (dateString: string | null | undefined) => {
    if (!dateString) return '-';
    return new Date(dateString).toLocaleDateString('de-DE', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit'
    });
  };

  return (
    <div className="max-w-7xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-8">
        <div className="flex items-center gap-3">
          <ClipboardList className="h-8 w-8 text-primary-600" />
          <div>
            <h1 className="text-3xl font-bold text-gray-900">IJP-Aufträge</h1>
            <p className="text-gray-600">Vermittlungsaufträge von Bewerbern</p>
          </div>
        </div>
        <button onClick={handleExportCSV} className="btn-primary flex items-center gap-2">
          <Download className="h-5 w-5" />
          CSV Export
        </button>
      </div>

      {/* Filter */}
      <div className="card mb-6 space-y-4">
        {/* Zeile 1: Suche + Stellenart + Status */}
        <div className="grid md:grid-cols-4 gap-4">
          <form onSubmit={handleSearch} className="md:col-span-2">
            <div className="relative">
              <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400" />
              <input
                type="text"
                className="input-styled pl-10 pr-20"
                placeholder="Bewerber suchen..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <button type="submit" className="absolute right-2 top-1/2 -translate-y-1/2 btn-primary py-1 px-3 text-sm">
                Suchen
              </button>
            </div>
          </form>

          <div className="relative">
            <select
              className="input-styled appearance-none pr-10"
              value={positionTypeFilter}
              onChange={(e) => { setPositionTypeFilter(e.target.value); setPage(0); }}
            >
              <option value="">Alle Stellenarten</option>
              {Object.entries(positionTypeLabels).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
            <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
          </div>

          <div className="relative">
            <select
              className="input-styled appearance-none pr-10"
              value={statusFilter}
              onChange={(e) => { setStatusFilter(e.target.value); setPage(0); }}
            >
              <option value="">Alle Status</option>
              {statusOptions.map((status) => (
                <option key={status.value} value={status.value}>
                  {status.is_internal ? `🔒 ${status.label}` : status.label}
                </option>
              ))}
            </select>
            <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
          </div>
        </div>

        {/* Zeile 2: Partner + Datum */}
        <div className="grid md:grid-cols-4 gap-4 pt-3 border-t border-gray-100">
          {/* Partner-Mehrfachauswahl (einschließen / ausschließen) */}
          <div>
            <label className="text-xs text-gray-500 block mb-1">Partner</label>
            <div className="relative" ref={partnerDropdownRef}>
              <button
                type="button"
                onClick={() => setPartnerDropdownOpen((v) => !v)}
                className="input-styled appearance-none pr-10 text-left w-full truncate"
              >
                {partnerSel.length === 0
                  ? 'Alle Partner'
                  : `${partnerMode === 'exclude' ? 'Ausgeschlossen' : 'Nur'}: ${partnerSel.length} Partner`}
              </button>
              <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />

              {partnerDropdownOpen && (
                <div className="absolute z-20 mt-1 w-[320px] max-w-[90vw] bg-white border border-gray-200 rounded-xl shadow-lg p-2">
                  {/* Modus-Umschalter */}
                  <div className="flex rounded-lg bg-gray-100 p-0.5 mb-2 text-xs font-medium">
                    <button
                      type="button"
                      onClick={() => { setPartnerMode('include'); setPage(0); }}
                      className={`flex-1 px-2 py-1.5 rounded-md transition-colors ${partnerMode === 'include' ? 'bg-white shadow text-gray-900' : 'text-gray-500'}`}
                    >
                      Nur diese
                    </button>
                    <button
                      type="button"
                      onClick={() => { setPartnerMode('exclude'); setPage(0); }}
                      className={`flex-1 px-2 py-1.5 rounded-md transition-colors ${partnerMode === 'exclude' ? 'bg-white shadow text-gray-900' : 'text-gray-500'}`}
                    >
                      Ausschließen
                    </button>
                  </div>

                  <div className="flex items-center justify-between px-1 mb-1">
                    <span className="text-xs text-gray-400">
                      {partnerMode === 'exclude' ? 'Diese Partner ausblenden' : 'Nur diese Partner zeigen'}
                    </span>
                    {partnerSel.length > 0 && (
                      <button type="button" onClick={() => { setPartnerSel([]); setPage(0); }}
                        className="text-xs text-blue-600 hover:underline">Leeren</button>
                    )}
                  </div>

                  <div className="max-h-64 overflow-y-auto">
                    {inviteSources.length === 0 && (
                      <p className="text-sm text-gray-400 px-2 py-3 text-center">Keine Partner vorhanden</p>
                    )}
                    {inviteSources.map((src) => {
                      const link = partnerLinks.find((l) => l.partner_source === src);
                      const label = link && link.name && link.name !== src ? `${link.name} (${src})` : src;
                      const checked = partnerSel.includes(src);
                      return (
                        <label key={src} className="flex items-center gap-2 px-2 py-1.5 rounded-lg hover:bg-gray-50 cursor-pointer text-sm">
                          <input
                            type="checkbox"
                            className="h-4 w-4 accent-blue-600 shrink-0"
                            checked={checked}
                            onChange={(e) => {
                              setPartnerSel((prev) => e.target.checked ? [...prev, src] : prev.filter((s) => s !== src));
                              setPage(0);
                            }}
                          />
                          <span className="truncate">{label}</span>
                        </label>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Datum von */}
          <div>
            <label className="text-xs text-gray-500 block mb-1">Beauftragt ab</label>
            <input
              type="date"
              className="input-styled"
              value={dateFrom}
              onChange={(e) => { setDateFrom(e.target.value); setPage(0); }}
            />
          </div>

          {/* Datum bis */}
          <div>
            <label className="text-xs text-gray-500 block mb-1">Beauftragt bis</label>
            <input
              type="date"
              className="input-styled"
              value={dateTo}
              onChange={(e) => { setDateTo(e.target.value); setPage(0); }}
            />
          </div>

          {/* Reset */}
          {(partnerSel.length > 0 || dateFrom || dateTo) && (
            <div className="flex items-end">
              <button
                onClick={() => { setPartnerSel([]); setDateFrom(''); setDateTo(''); setPage(0); }}
                className="text-sm text-gray-500 hover:text-gray-700 underline"
              >
                Datum/Partner zurücksetzen
              </button>
            </div>
          )}
        </div>

        {/* Zeile 3: Geschlecht / Nationalität / Deutschkenntnisse / Sortierung */}
        <div className="grid md:grid-cols-4 gap-4 pt-3 border-t border-gray-100">
          <div>
            <label className="text-xs text-gray-500 block mb-1">Geschlecht</label>
            <div className="relative">
              <select className="input-styled appearance-none pr-10" value={genderFilter}
                onChange={(e) => { setGenderFilter(e.target.value); setPage(0); }}>
                <option value="">Alle</option>
                <option value="male">Männlich</option>
                <option value="female">Weiblich</option>
                <option value="diverse">Divers</option>
              </select>
              <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
            </div>
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Nationalität</label>
            <div className="relative">
              <select className="input-styled appearance-none pr-10" value={nationalityFilter}
                onChange={(e) => { setNationalityFilter(e.target.value); setPage(0); }}>
                <option value="">Alle</option>
                {nationalities.map((n) => (
                  <option key={n.value} value={n.value}>{n.label}</option>
                ))}
              </select>
              <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
            </div>
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Deutschkenntnisse</label>
            <div className="relative">
              <select className="input-styled appearance-none pr-10" value={germanFilter}
                onChange={(e) => { setGermanFilter(e.target.value); setPage(0); }}>
                <option value="">Alle</option>
                <option value="none">Keine</option>
                <option value="a1">A1</option>
                <option value="a2">A2</option>
                <option value="b1">B1</option>
                <option value="b2">B2</option>
                <option value="c1">C1</option>
                <option value="c2">C2</option>
              </select>
              <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
            </div>
          </div>
          <div>
            <label className="text-xs text-gray-500 block mb-1">Sortierung</label>
            <div className="relative">
              <select className="input-styled appearance-none pr-10" value={sort}
                onChange={(e) => { setSort(e.target.value); setPage(0); }}>
                <option value="">Datum (neueste zuerst)</option>
                <option value="german_desc">Deutsch: hoch → niedrig</option>
                <option value="german_asc">Deutsch: niedrig → hoch</option>
                <option value="ferien_start_asc">Semesterferien Start: früh → spät</option>
                <option value="ferien_start_desc">Semesterferien Start: spät → früh</option>
                <option value="ferien_end_asc">Semesterferien Ende: früh → spät</option>
                <option value="ferien_end_desc">Semesterferien Ende: spät → früh</option>
              </select>
              <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
            </div>
          </div>
        </div>

        {/* Zeile 4: Arbeitgeber (zugeteilter CRM-Betrieb) */}
        <div className="grid md:grid-cols-4 gap-4 pt-3 border-t border-gray-100">
          <div>
            <label className="text-xs text-gray-500 block mb-1">Arbeitgeber</label>
            <div className="relative">
              <select className="input-styled appearance-none pr-10" value={betriebFilter}
                onChange={(e) => { setBetriebFilter(e.target.value); setPage(0); }}>
                <option value="">Alle Arbeitgeber</option>
                <option value="0">— Ohne Zuteilung —</option>
                {betriebe.map((b) => (
                  <option key={b.id} value={String(b.id)}>{b.name}</option>
                ))}
              </select>
              <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
            </div>
          </div>
        </div>

        {/* Aktive Filter Chips */}
        {(statusFilter || positionTypeFilter || partnerSel.length > 0 || genderFilter || nationalityFilter || germanFilter || betriebFilter || sort || dateFrom || dateTo) && (
          <div className="flex items-center gap-2 flex-wrap pt-3 border-t border-gray-100">
            <Filter className="h-4 w-4 text-gray-500 shrink-0" />
            <span className="text-sm text-gray-500">Aktive Filter:</span>
            {positionTypeFilter && (
              <span className="px-2 py-1 bg-blue-100 text-blue-800 rounded-full text-sm">
                {positionTypeLabels[positionTypeFilter]}
                <button onClick={() => setPositionTypeFilter('')} className="ml-1 hover:text-blue-600">×</button>
              </span>
            )}
            {statusFilter && (
              <span className="px-2 py-1 bg-purple-100 text-purple-800 rounded-full text-sm">
                {statusOptions.find(s => s.value === statusFilter)?.label}
                <button onClick={() => setStatusFilter('')} className="ml-1 hover:text-purple-600">×</button>
              </span>
            )}
            {partnerSel.map((src) => {
              const link = partnerLinks.find((l) => l.partner_source === src);
              const label = link && link.name && link.name !== src ? link.name : src;
              return (
                <span key={src} className={`px-2 py-1 rounded-full text-sm ${partnerMode === 'exclude' ? 'bg-red-100 text-red-800' : 'bg-green-100 text-green-800'}`}>
                  {partnerMode === 'exclude' ? '⊘ ' : ''}{label}
                  <button onClick={() => { setPartnerSel((prev) => prev.filter((s) => s !== src)); setPage(0); }} className="ml-1 hover:opacity-70">×</button>
                </span>
              );
            })}
            {(dateFrom || dateTo) && (
              <span className="px-2 py-1 bg-orange-100 text-orange-800 rounded-full text-sm">
                {dateFrom && dateTo ? `${dateFrom} – ${dateTo}` : dateFrom ? `ab ${dateFrom}` : `bis ${dateTo}`}
                <button onClick={() => { setDateFrom(''); setDateTo(''); }} className="ml-1 hover:text-orange-600">×</button>
              </span>
            )}
            {betriebFilter && (
              <span className="px-2 py-1 bg-teal-100 text-teal-800 rounded-full text-sm">
                {betriebFilter === '0' ? 'Ohne Zuteilung' : (betriebe.find(b => String(b.id) === betriebFilter)?.name || 'Arbeitgeber')}
                <button onClick={() => { setBetriebFilter(''); setPage(0); }} className="ml-1 hover:text-teal-600">×</button>
              </span>
            )}
            <button
              onClick={() => { setStatusFilter(''); setPositionTypeFilter(''); setPartnerSel([]); setGenderFilter(''); setNationalityFilter(''); setGermanFilter(''); setBetriebFilter(''); setSort(''); setDateFrom(''); setDateTo(''); }}
              className="text-sm text-gray-500 hover:text-gray-700 ml-2"
            >
              Alle zurücksetzen
            </button>
          </div>
        )}
      </div>

      {/* Statistik */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-6">
        <div className="card py-4">
          <p className="text-3xl font-bold text-gray-900">{total}</p>
          <p className="text-sm text-gray-500">Aufträge gesamt</p>
        </div>
        <div className="card py-4">
          <p className="text-3xl font-bold text-yellow-600">
            {requests.filter(r => r.status === 'pending').length}
          </p>
          <p className="text-sm text-gray-500">Neu eingegangen</p>
        </div>
        <div className="card py-4">
          <p className="text-3xl font-bold text-indigo-600">
            {requests.filter(r => ['in_review', 'searching'].includes(r.status)).length}
          </p>
          <p className="text-sm text-gray-500">In Bearbeitung</p>
        </div>
        <div className="card py-4">
          <p className="text-3xl font-bold text-green-600">
            {requests.filter(r => ['placed', 'completed'].includes(r.status)).length}
          </p>
          <p className="text-sm text-gray-500">Erfolgreich vermittelt</p>
        </div>
      </div>

      {/* Tabelle */}
      <div className="card overflow-hidden">
        {loading ? (
          <div className="flex justify-center py-12">
            <Loader2 className="h-12 w-12 text-primary-600 animate-spin" />
          </div>
        ) : requests.length === 0 ? (
          <div className="text-center py-12">
            <ClipboardList className="h-16 w-16 text-gray-300 mx-auto mb-4" />
            <p className="text-gray-500">Keine IJP-Aufträge gefunden</p>
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">Bewerber</th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">Kontakt</th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">Stellenart</th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">Geschlecht</th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">
                      <button
                        type="button"
                        onClick={() => { setSort(s => s === 'german_desc' ? 'german_asc' : s === 'german_asc' ? '' : 'german_desc'); setPage(0); }}
                        className="inline-flex items-center gap-1 hover:text-primary-600"
                        title="Nach Deutschkenntnissen sortieren"
                      >
                        Deutsch
                        {sort === 'german_desc' ? <ArrowDown className="h-3.5 w-3.5" /> : sort === 'german_asc' ? <ArrowUp className="h-3.5 w-3.5" /> : <ArrowUpDown className="h-3.5 w-3.5 text-gray-400" />}
                      </button>
                    </th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">
                      <button
                        type="button"
                        onClick={() => { setSort(s => s === 'ferien_start_asc' ? 'ferien_start_desc' : s === 'ferien_start_desc' ? '' : 'ferien_start_asc'); setPage(0); }}
                        className="inline-flex items-center gap-1 hover:text-primary-600"
                        title="Nach Semesterferien-Start sortieren (Dropdown für Ende)"
                      >
                        Semesterferien
                        {sort === 'ferien_start_asc' ? <ArrowUp className="h-3.5 w-3.5" /> : sort === 'ferien_start_desc' ? <ArrowDown className="h-3.5 w-3.5" /> : <ArrowUpDown className="h-3.5 w-3.5 text-gray-400" />}
                      </button>
                    </th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">Partner</th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">
                      <button
                        type="button"
                        onClick={() => { setSort(s => s === 'status_asc' ? 'status_desc' : s === 'status_desc' ? '' : 'status_asc'); setPage(0); }}
                        className="inline-flex items-center gap-1 hover:text-primary-600"
                        title="Nach Status sortieren (Pipeline-Reihenfolge)"
                      >
                        Status
                        {sort === 'status_asc' ? <ArrowUp className="h-3.5 w-3.5" /> : sort === 'status_desc' ? <ArrowDown className="h-3.5 w-3.5" /> : <ArrowUpDown className="h-3.5 w-3.5 text-gray-400" />}
                      </button>
                    </th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">Datenschutz</th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">Datum</th>
                    <th className="px-4 py-3 text-left text-sm font-semibold text-gray-900">Dok.</th>
                    <th className="px-4 py-3 text-right text-sm font-semibold text-gray-900">Aktionen</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200">
                  {requests.map((req) => (
                    <tr key={req.id} className="hover:bg-gray-50">
                      <td className="px-4 py-3">
                        <div className="font-medium text-gray-900">{req.applicant_name}</div>
                        {req.assigned_betrieb_name && (
                          <div className="text-xs text-gray-500 flex items-center gap-1 mt-0.5">
                            <Building2 className="h-3 w-3" />{req.assigned_betrieb_name}
                          </div>
                        )}
                        {req.partner_employer_wish && req.partner_employer_wish !== req.assigned_betrieb_name && (
                          <div className="text-xs text-blue-700 flex items-center gap-1 mt-0.5" title="Wunsch-Arbeitgeber laut Partner (nur Vorschlag)">
                            ★ Wunsch Partner: {req.partner_employer_wish}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-sm">
                        <div className="flex flex-col gap-1">
                          {req.applicant_email && (
                            <a href={`mailto:${req.applicant_email}`} className="text-primary-600 hover:underline flex items-center gap-1">
                              <Mail className="h-3 w-3" />{req.applicant_email}
                            </a>
                          )}
                          {req.applicant_phone && (
                            <span className="text-gray-600 flex items-center gap-1">
                              <Phone className="h-3 w-3" />{req.applicant_phone}
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        {req.position_type && (
                          <span className="px-2 py-1 bg-gray-100 text-gray-700 rounded text-xs">
                            {positionTypeLabels[req.position_type] || req.position_type}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-sm text-gray-700">
                        <div>{req.gender_label || <span className="text-gray-400">–</span>}</div>
                        {req.nationality_label && (
                          <div className="text-xs text-gray-400">{req.nationality_label}</div>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        {req.german_level && req.german_level !== 'none' ? (
                          <span className="px-2 py-1 bg-blue-50 text-blue-700 rounded text-xs font-medium">{req.german_level_label}</span>
                        ) : (
                          <span className="text-gray-400 text-xs">{req.german_level === 'none' ? 'Keine' : '–'}</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-sm text-gray-700 whitespace-nowrap">
                        {req.semester_break_start || req.semester_break_end ? (
                          <span>{formatDate(req.semester_break_start)} – {formatDate(req.semester_break_end)}</span>
                        ) : (
                          <span className="text-gray-400 text-xs">–</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        {req.invite_source ? (
                          <span className="px-2 py-1 bg-purple-100 text-purple-700 rounded text-xs flex items-center gap-1 w-fit">
                            <Users className="h-3 w-3" />
                            {req.invite_source}
                          </span>
                        ) : (
                          <span className="text-gray-400 text-xs">Direkt</span>
                        )}
                      </td>
                      <td className="px-4 py-3">
                        <span className={`px-2 py-1 rounded-full text-xs font-medium border ${statusColors[req.status_color] || statusColors.gray}`}>
                          {req.status_label}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        {req.privacy_consent ? (
                          <span className="text-green-600 flex items-center gap-1">
                            <CheckCircle className="h-4 w-4" />
                            <span className="text-xs">{formatDate(req.privacy_consent_date)}</span>
                          </span>
                        ) : (
                          <span className="text-red-600">Nein</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-gray-600 text-sm">
                        {formatDate(req.created_at)}
                      </td>
                      <td className="px-4 py-3">
                        <span className="px-2 py-1 bg-gray-100 rounded text-sm">
                          {req.document_count}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center justify-end gap-1">
                          <button
                            onClick={() => loadRequestDetails(req.id)}
                            className="p-2 text-gray-500 hover:text-primary-600 hover:bg-primary-50 rounded-lg"
                            title="Details"
                          >
                            <Eye className="h-4 w-4" />
                          </button>
                          {req.document_count > 0 && (
                            <button
                              onClick={() => handleDownloadDocuments(req.id, req.applicant_name)}
                              className="p-2 text-gray-500 hover:text-green-600 hover:bg-green-50 rounded-lg"
                              title="Dokumente herunterladen"
                            >
                              <Download className="h-4 w-4" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Pagination */}
            <div className="flex items-center justify-between px-4 py-3 border-t">
              <p className="text-sm text-gray-600">
                Zeige {page * limit + 1}-{Math.min((page + 1) * limit, total)} von {total}
              </p>
              <div className="flex gap-2">
                <button
                  onClick={() => setPage(p => Math.max(0, p - 1))}
                  disabled={page === 0}
                  className="btn-secondary text-sm disabled:opacity-50"
                >
                  Zurück
                </button>
                <button
                  onClick={() => setPage(p => p + 1)}
                  disabled={(page + 1) * limit >= total}
                  className="btn-secondary text-sm disabled:opacity-50"
                >
                  Weiter
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Detail Modal */}
      {selectedRequest && (
        <div className="fixed inset-0 bg-black/50 flex items-start justify-center z-50 p-4 overflow-y-auto">
          <div className="bg-white rounded-2xl shadow-xl w-full max-w-4xl my-8">
            {detailsLoading ? (
              <div className="p-12 flex justify-center">
                <Loader2 className="h-12 w-12 text-primary-600 animate-spin" />
              </div>
            ) : requestDetails ? (
              <>
                {/* Header */}
                <div className="flex items-center justify-between p-6 border-b">
                  <div>
                    <h2 className="text-2xl font-bold text-gray-900">
                      IJP-Auftrag #{requestDetails.request.id}
                    </h2>
                    <p className="text-gray-500">
                      {requestDetails.applicant.first_name} {requestDetails.applicant.last_name}
                    </p>
                    <div className="flex items-center gap-2 mt-2 flex-wrap">
                      {requestDetails.request.position_type && (
                        <span className="px-3 py-1 bg-primary-100 text-primary-800 rounded-full text-sm font-medium">
                          📋 {positionTypeLabels[requestDetails.request.position_type] || requestDetails.request.position_type}
                        </span>
                      )}
                      <div className="flex items-center gap-2 bg-purple-50 border border-purple-200 rounded-lg px-2 py-1">
                        <Users className="h-4 w-4 text-purple-700 shrink-0" />
                        <label className="text-xs text-purple-800 font-medium shrink-0">Quelle:</label>
                        <div className="relative">
                          <select
                            value={sourceEdit}
                            onChange={(e) => setSourceEdit(e.target.value)}
                            className="appearance-none text-sm bg-white border border-purple-200 rounded pl-2 pr-7 py-1 max-w-[240px] cursor-pointer focus:ring-2 focus:ring-purple-400 outline-none"
                            title="Partner-Quelle nachträglich zuordnen"
                          >
                            <option value="">Direkt (keine Quelle)</option>
                            {sourceEdit && !partnerLinks.some((l) => l.partner_source === sourceEdit) && (
                              <option value={sourceEdit}>{sourceEdit} (aktuell)</option>
                            )}
                            {partnerLinks.map((l, idx) => (
                              <option key={`${l.partner_source}-${idx}`} value={l.partner_source}>
                                {l.name} ({l.partner_source})
                              </option>
                            ))}
                          </select>
                          <ChevronDown className="h-4 w-4 text-purple-400 absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none" />
                        </div>
                        {sourceEdit !== (requestDetails.applicant.invite_source || '') && (
                          <button
                            onClick={handleSaveSource}
                            disabled={savingSource}
                            className="text-xs bg-purple-600 text-white px-2 py-1 rounded hover:bg-purple-700 disabled:opacity-50 shrink-0"
                          >
                            {savingSource ? '…' : 'Speichern'}
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                  <button 
                    onClick={() => { setSelectedRequest(null); setRequestDetails(null); }}
                    className="p-2 hover:bg-gray-100 rounded-lg"
                  >
                    <X className="h-6 w-6" />
                  </button>
                </div>

                <div className="p-6 grid lg:grid-cols-2 gap-6 overflow-hidden">
                  {/* Linke Spalte */}
                  <div className="space-y-6 min-w-0">
                    {/* Profil-Vollständigkeit (nur Studentenferienjob) */}
                    {requestDetails.request.position_type === 'studentenferienjob' && (() => {
                      const a: any = requestDetails.applicant;
                      const ad = a.address || {};
                      const ua = a.university_address || {};
                      const miss: string[] = [];
                      if (!a.phone) miss.push('Telefon');
                      if (!a.date_of_birth) miss.push('Geburtsdatum');
                      if (!ad.street || !ad.postal_code || !ad.city || !ad.country) miss.push('Eigene Adresse (vollständig)');
                      if (!ua.street || !ua.postal_code || !ua.city || !ua.country) miss.push('Uni-Adresse (vollständig)');
                      if (!a.semester_break_start || !a.semester_break_end) miss.push('Semesterferien');
                      if (miss.length === 0) return null;
                      return (
                        <div className="bg-red-50 border-2 border-red-200 rounded-xl p-4">
                          <p className="font-bold text-red-800 mb-1">⚠️ Profil unvollständig</p>
                          <p className="text-sm text-red-700 mb-2">Der Student hat sein Profil noch nicht vollständig ausgefüllt. Es fehlt:</p>
                          <ul className="list-disc list-inside text-sm text-red-900 space-y-0.5">
                            {miss.map((m, i) => <li key={i}>{m}</li>)}
                          </ul>
                        </div>
                      );
                    })()}

                    {/* Kontaktdaten */}
                    <div className="bg-gray-50 rounded-xl p-4">
                      <h3 className="font-bold text-gray-900 mb-3 flex items-center gap-2">
                        <User className="h-5 w-5 text-primary-600" />
                        Kontaktdaten
                      </h3>
                      <div className="space-y-2 text-sm">
                        <p className="flex items-center gap-2">
                          <Mail className="h-4 w-4 text-gray-400" />
                          <a href={`mailto:${requestDetails.applicant.email}`} className="text-primary-600 hover:underline">
                            {requestDetails.applicant.email}
                          </a>
                        </p>
                        <p className="flex items-center gap-2">
                          <Phone className="h-4 w-4 text-gray-400" />
                          {requestDetails.applicant.phone || '-'}
                        </p>
                        <p className="flex items-start gap-2">
                          <MapPin className="h-4 w-4 text-gray-400 mt-0.5" />
                          <span>
                            {[requestDetails.applicant.address.street, requestDetails.applicant.address.house_number].filter(Boolean).join(' ') || '—'}
                            {(requestDetails.applicant.address.postal_code || requestDetails.applicant.address.city) && (
                              <><br />{[requestDetails.applicant.address.postal_code, requestDetails.applicant.address.city].filter(Boolean).join(' ')}</>
                            )}
                            {requestDetails.applicant.address.country && <><br />{requestDetails.applicant.address.country}</>}
                          </span>
                        </p>
                        <p className="flex items-center gap-2">
                          <Calendar className="h-4 w-4 text-gray-400" />
                          Geboren: {formatDate(requestDetails.applicant.date_of_birth)}
                        </p>
                      </div>
                    </div>

                    {/* Qualifikationen */}
                    <div className="bg-gray-50 rounded-xl p-4">
                      <h3 className="font-bold text-gray-900 mb-3 flex items-center gap-2">
                        <GraduationCap className="h-5 w-5 text-primary-600" />
                        Qualifikationen
                      </h3>
                      <div className="space-y-2 text-sm">
                        <p>
                          <strong>Auftrags-Stellenart:</strong>{' '}
                          <span className="px-2 py-0.5 bg-primary-100 text-primary-800 rounded text-xs font-medium">
                            {positionTypeLabels[requestDetails.request.position_type] || '-'}
                          </span>
                        </p>
                        {requestDetails.applicant.position_type && requestDetails.applicant.position_type !== requestDetails.request.position_type && (
                          <p className="text-gray-500 text-xs">
                            (Profil-Stellenart: {positionTypeLabels[requestDetails.applicant.position_type]})
                          </p>
                        )}
                        <p><strong>Deutsch:</strong> {requestDetails.applicant.german_level || '-'}</p>
                        <p><strong>Englisch:</strong> {requestDetails.applicant.english_level || '-'}</p>
                        <p><strong>Berufserfahrung:</strong> {requestDetails.applicant.work_experience_years || 0} Jahre</p>
                        {requestDetails.applicant.university_name && (
                          <p><strong>Universität:</strong> {requestDetails.applicant.university_name}</p>
                        )}
                        {requestDetails.applicant.university_address && (requestDetails.applicant.university_address.street || requestDetails.applicant.university_address.city) && (
                          <p><strong>Uni-Adresse:</strong>{' '}
                            {[requestDetails.applicant.university_address.street, requestDetails.applicant.university_address.house_number].filter(Boolean).join(' ')}
                            {(requestDetails.applicant.university_address.postal_code || requestDetails.applicant.university_address.city) ? `, ${[requestDetails.applicant.university_address.postal_code, requestDetails.applicant.university_address.city].filter(Boolean).join(' ')}` : ''}
                            {requestDetails.applicant.university_address.country ? `, ${requestDetails.applicant.university_address.country}` : ''}
                          </p>
                        )}
                        {requestDetails.applicant.field_of_study && (
                          <p><strong>Studiengang:</strong> {requestDetails.applicant.field_of_study}</p>
                        )}
                        {requestDetails.applicant.current_semester && (
                          <p><strong>Semester:</strong> {requestDetails.applicant.current_semester}. Semester</p>
                        )}
                        
                        {/* Semesterferien - für Studentenferienjobs immer anzeigen */}
                        {requestDetails.request.position_type === 'studentenferienjob' && (
                          requestDetails.applicant.semester_break_start || requestDetails.applicant.semester_break_end ? (
                            <div className="mt-2 p-2 bg-green-50 rounded border border-green-200">
                              <p className="text-green-700 font-medium">
                                <strong>📅 Semesterferien:</strong>{' '}
                                {requestDetails.applicant.semester_break_start ? new Date(requestDetails.applicant.semester_break_start).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '?'} 
                                {' - '}
                                {requestDetails.applicant.semester_break_end ? new Date(requestDetails.applicant.semester_break_end).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }) : '?'}
                              </p>
                            </div>
                          ) : (
                            <div className="mt-2 p-2 bg-yellow-50 rounded border border-yellow-200">
                              <p className="text-yellow-700 font-medium">
                                <strong>📅 Semesterferien:</strong>{' '}
                                <span className="italic">Nicht angegeben</span>
                              </p>
                            </div>
                          )
                        )}
                      </div>
                    </div>

                    {/* Dokumente */}
                    <div className="bg-gray-50 rounded-xl p-4">
                      <div className="flex items-center justify-between mb-3 gap-2 flex-wrap">
                        <h3 className="font-bold text-gray-900 flex items-center gap-2">
                          <FileText className="h-5 w-5 text-primary-600" />
                          Dokumente ({requestDetails.documents.length})
                        </h3>
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                          <button
                            onClick={() => setShowReqDocs((v) => !v)}
                            className="text-sm text-amber-700 hover:text-amber-800 flex items-center gap-1"
                          >
                            <FileText className="h-4 w-4" />
                            Unterlagen nachfordern
                          </button>
                          <button
                            onClick={() => setShowSendDoc((v) => !v)}
                            className="text-sm text-green-700 hover:text-green-800 flex items-center gap-1"
                          >
                            <Upload className="h-4 w-4" />
                            Dokument senden
                          </button>
                          {requestDetails.documents.length > 0 && (() => {
                            const allShared = requestDetails.documents.every((d: Document) => d.shared_with_betrieb);
                            return (
                              <button
                                onClick={() => setAllDocShare(!allShared)}
                                disabled={bulkSharing}
                                title={allShared ? 'Alle Unterlagen für die Firma verbergen' : 'Alle Unterlagen für die zugeteilte Firma freigeben'}
                                className={`text-sm flex items-center gap-1 disabled:opacity-50 ${allShared ? 'text-gray-600 hover:text-gray-800' : 'text-green-700 hover:text-green-800'}`}
                              >
                                {bulkSharing ? <Loader2 className="h-4 w-4 animate-spin" /> : allShared ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                                {allShared ? 'Alle verbergen' : 'Alle freigeben'}
                              </button>
                            );
                          })()}
                          {requestDetails.documents.length > 0 && requestDetails?.doc_routing?.has_partner && (() => {
                            const allPartner = requestDetails.documents.every((d: Document) => d.shared_with_partner);
                            return (
                              <button
                                onClick={() => setAllDocPartnerShare(!allPartner)}
                                disabled={bulkPartnerSharing}
                                title={allPartner ? 'Alle Unterlagen für den Partner verbergen' : 'Alle Unterlagen an den Partner freigeben'}
                                className={`text-sm flex items-center gap-1 disabled:opacity-50 ${allPartner ? 'text-gray-600 hover:text-gray-800' : 'text-blue-700 hover:text-blue-800'}`}
                              >
                                {bulkPartnerSharing ? <Loader2 className="h-4 w-4 animate-spin" /> : allPartner ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                                {allPartner ? 'Alle vom Partner verbergen' : 'Alle an Partner'}
                              </button>
                            );
                          })()}
                          {requestDetails.documents.length > 0 && (
                            <button
                              onClick={() => handleDownloadDocuments(requestDetails.request.id, `${requestDetails.applicant.first_name}_${requestDetails.applicant.last_name}`)}
                              className="text-sm text-primary-600 hover:text-primary-700 flex items-center gap-1"
                            >
                              <Download className="h-4 w-4" />
                              Alle herunterladen
                            </button>
                          )}
                        </div>
                      </div>

                      {showReqDocs && (
                        <div className="mb-3 p-3 rounded-lg border-2 border-amber-200 bg-amber-50">
                          <p className="text-sm font-medium text-amber-800 mb-2">Welche Unterlagen fehlen?</p>
                          <div className="flex flex-wrap gap-2 mb-2">
                            {DOC_OPTIONS.map((opt) => {
                              const on = reqDocsTypes.includes(opt);
                              return (
                                <button
                                  key={opt}
                                  type="button"
                                  onClick={() => setReqDocsTypes((prev) => on ? prev.filter((x) => x !== opt) : [...prev, opt])}
                                  className={`px-2.5 py-1 rounded-full text-xs font-medium border-2 ${on ? 'border-amber-500 bg-amber-100 text-amber-800' : 'border-gray-200 bg-white text-gray-600 hover:border-gray-300'}`}
                                >
                                  {opt}
                                </button>
                              );
                            })}
                          </div>
                          <textarea
                            value={reqDocsMessage}
                            onChange={(e) => setReqDocsMessage(e.target.value)}
                            placeholder="Optionale Nachricht an den Studenten…"
                            rows={2}
                            className="w-full text-sm border border-gray-300 rounded-lg px-2 py-1.5 mb-2"
                          />
                          <div className="flex items-center gap-2">
                            <button type="button" disabled={sendingReqDocs} onClick={sendRequestDocuments} className="bg-amber-600 text-white px-4 py-1.5 rounded-lg text-sm font-medium hover:bg-amber-700 disabled:opacity-50 inline-flex items-center gap-1">
                              {sendingReqDocs ? <Loader2 className="h-4 w-4 animate-spin" /> : null} Anforderung senden
                            </button>
                            <button type="button" onClick={() => setShowReqDocs(false)} className="text-sm text-gray-500 hover:text-gray-700">Abbrechen</button>
                          </div>
                        </div>
                      )}

                      {showSendDoc && (
                        <div className="mb-3 p-3 rounded-lg border-2 border-green-200 bg-green-50">
                          <p className="text-sm font-medium text-green-800 mb-2">Unterlagen hochladen</p>

                          {/* Routing: nur wenn der Student über einen Partner kam */}
                          {requestDetails?.doc_routing?.has_partner && (
                            <div className="mb-3 p-2.5 rounded-lg border border-green-300 bg-white">
                              <p className="text-xs text-gray-600 mb-1.5">
                                Student über Partner <span className="font-semibold">{requestDetails.doc_routing.partner_name}</span>. Empfänger dieses Uploads:
                              </p>
                              <div className="inline-flex rounded-lg border border-gray-200 overflow-hidden mb-1">
                                <button
                                  type="button"
                                  onClick={() => setSendDocRecipient('partner')}
                                  className={`px-3 py-1.5 text-xs font-medium ${sendDocRecipient === 'partner' ? 'bg-green-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}
                                >
                                  An den Partner
                                </button>
                                <button
                                  type="button"
                                  onClick={() => setSendDocRecipient('student')}
                                  className={`px-3 py-1.5 text-xs font-medium border-l border-gray-200 ${sendDocRecipient === 'student' ? 'bg-green-600 text-white' : 'bg-white text-gray-600 hover:bg-gray-50'}`}
                                >
                                  An den Student
                                </button>
                              </div>
                              <p className="text-[11px] text-gray-500">
                                {sendDocRecipient === 'partner'
                                  ? 'Der Partner sieht die Datei(en) im Partner-Portal zum Download und bekommt eine Hinweis-E-Mail. Der Student wird nicht benachrichtigt.'
                                  : 'Landet in den Dokumenten des Studenten + Benachrichtigung & E-Mail.'}
                              </p>
                              <div className="mt-2 pt-2 border-t border-gray-100 flex items-center gap-2 flex-wrap">
                                <span className="text-[11px] text-gray-500">Standard für diesen Studenten:</span>
                                <select
                                  disabled={savingRouting}
                                  value={requestDetails.doc_routing.documents_recipient || 'default'}
                                  onChange={(e) => setStudentRouting(e.target.value as 'partner' | 'student' | 'default')}
                                  className="text-[11px] border border-gray-300 rounded px-1.5 py-1 bg-white"
                                >
                                  <option value="default">Partner-Standard ({requestDetails.doc_routing.partner_default_recipient === 'partner' ? 'Partner' : 'Student'})</option>
                                  <option value="partner">Immer an den Partner</option>
                                  <option value="student">Immer an den Student</option>
                                </select>
                                <span className="text-[11px] text-gray-400">(jederzeit änderbar)</span>
                              </div>
                            </div>
                          )}

                          <div className="flex flex-wrap gap-2 mb-2">
                            {['Arbeitsgenehmigung', 'Arbeitsvertrag', 'Sonstiges'].map((opt) => {
                              const on = sendDocLabel === opt || (opt === 'Sonstiges' && !['Arbeitsgenehmigung', 'Arbeitsvertrag'].includes(sendDocLabel));
                              return (
                                <button
                                  key={opt}
                                  type="button"
                                  onClick={() => setSendDocLabel(opt === 'Sonstiges' ? '' : opt)}
                                  className={`px-2.5 py-1 rounded-full text-xs font-medium border-2 ${on ? 'border-green-500 bg-green-100 text-green-800' : 'border-gray-200 bg-white text-gray-600 hover:border-gray-300'}`}
                                >
                                  {opt}
                                </button>
                              );
                            })}
                          </div>
                          <input
                            type="text"
                            value={sendDocLabel}
                            onChange={(e) => setSendDocLabel(e.target.value)}
                            placeholder="Bezeichnung (z.B. Arbeitsvertrag)"
                            className="w-full text-sm border border-gray-300 rounded-lg px-2 py-1.5 mb-2"
                          />
                          <input
                            type="file"
                            accept="application/pdf"
                            multiple
                            onChange={(e) => setSendDocFiles(Array.from(e.target.files || []))}
                            className="w-full text-sm mb-2"
                          />
                          {sendDocFiles.length > 0 && (
                            <p className="text-xs text-gray-600 mb-2">{sendDocFiles.length} Datei(en) ausgewählt</p>
                          )}
                          <div className="flex items-center gap-2">
                            <button type="button" disabled={sendingDoc} onClick={handleSendDocuments} className="bg-green-600 text-white px-4 py-1.5 rounded-lg text-sm font-medium hover:bg-green-700 disabled:opacity-50 inline-flex items-center gap-1">
                              {sendingDoc ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />} Senden
                            </button>
                            <button type="button" onClick={() => setShowSendDoc(false)} className="text-sm text-gray-500 hover:text-gray-700">Abbrechen</button>
                          </div>
                          <p className="text-[11px] text-gray-500 mt-2">
                            Nur PDF. {requestDetails?.doc_routing?.has_partner && sendDocRecipient === 'partner'
                              ? `Wird dem Partner „${requestDetails.doc_routing.partner_name}" im Partner-Portal bereitgestellt.`
                              : 'Landet in den Dokumenten des Studenten + Benachrichtigung & E-Mail.'}
                          </p>
                        </div>
                      )}
                      {requestDetails.documents.length === 0 ? (
                        <p className="text-gray-500 text-sm">Keine Dokumente</p>
                      ) : (
                        <div className="space-y-2">
                          {requestDetails.documents.map((doc: Document) => (
                            <div key={doc.id} className="flex items-center justify-between gap-2 p-2 bg-white rounded-lg">
                              <div className="min-w-0">
                                <p className="text-sm truncate">{doc.original_name}</p>
                                <span className="inline-block mt-0.5 text-[11px] font-medium text-primary-700 bg-primary-50 border border-primary-100 rounded px-1.5 py-0.5">
                                  {DOC_TYPE_LABELS[doc.document_type] || doc.document_type}
                                </span>
                                {doc.shared_with_partner && (
                                  <span className="inline-block mt-0.5 ml-1 text-[11px] font-medium text-blue-700 bg-blue-50 border border-blue-100 rounded px-1.5 py-0.5">
                                    → Partner
                                  </span>
                                )}
                              </div>
                              <div className="flex items-center gap-2 shrink-0">
                                <button
                                  type="button"
                                  onClick={() => handleDownloadSingleDocument(doc)}
                                  disabled={downloadingDocId === doc.id}
                                  title="Dieses Dokument herunterladen"
                                  className="inline-flex items-center justify-center h-7 w-7 rounded-full border border-gray-200 text-gray-600 hover:bg-gray-50 hover:text-primary-700 disabled:opacity-50"
                                >
                                  {downloadingDocId === doc.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Download className="h-3.5 w-3.5" />}
                                </button>
                                {requestDetails?.doc_routing?.has_partner && (
                                  <button
                                    type="button"
                                    onClick={() => toggleDocPartnerShare(doc)}
                                    title={doc.shared_with_partner
                                      ? 'Im Partner-Portal sichtbar – klicken zum Verbergen'
                                      : 'Nachträglich an den Partner freigeben (im Partner-Portal zum Download)'}
                                    className={`inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full border transition ${doc.shared_with_partner ? 'bg-blue-50 text-blue-700 border-blue-200' : 'bg-gray-50 text-gray-400 border-gray-200'}`}
                                  >
                                    {doc.shared_with_partner ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                                    Partner
                                  </button>
                                )}
                                <button
                                  type="button"
                                  onClick={() => toggleDocShare(doc)}
                                  title={doc.shared_with_betrieb
                                    ? 'Für die zugeteilte Firma sichtbar – klicken zum Verbergen'
                                    : 'Für die zugeteilte Firma verborgen – klicken zum Freigeben'}
                                  className={`inline-flex items-center gap-1 text-xs px-2 py-0.5 rounded-full border transition ${doc.shared_with_betrieb ? 'bg-green-50 text-green-700 border-green-200' : 'bg-gray-50 text-gray-400 border-gray-200'}`}
                                >
                                  {doc.shared_with_betrieb ? <Eye className="h-3.5 w-3.5" /> : <EyeOff className="h-3.5 w-3.5" />}
                                  {doc.shared_with_betrieb ? 'Firma' : 'verborgen'}
                                </button>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>

                    {/* Vertrag */}
                    <div className="bg-gray-50 rounded-xl p-4">
                      <h3 className="font-bold text-gray-900 flex items-center gap-2 mb-3">
                        <FileSignature className="h-5 w-5 text-primary-600" />
                        Vertrag
                      </h3>

                      {contract ? (
                        <div className="space-y-3">
                          <div className="flex items-center gap-2">
                            {contract.status === 'signed' ? (
                              <span className="px-3 py-1 rounded-full text-sm font-medium bg-green-100 text-green-800 flex items-center gap-1">
                                <CheckCircle className="h-4 w-4" /> Unterschrieben
                              </span>
                            ) : (
                              <span className="px-3 py-1 rounded-full text-sm font-medium bg-yellow-100 text-yellow-800">
                                Gesendet – wartet auf Unterschrift
                              </span>
                            )}
                          </div>
                          <div className="flex flex-wrap gap-2">
                            <button onClick={() => handleDownloadContract('generated')} className="text-sm btn-secondary flex items-center gap-1">
                              <Download className="h-4 w-4" /> Gesendetes PDF
                            </button>
                            {contract.status === 'signed' && (
                              <button onClick={() => handleDownloadContract('signed')} className="text-sm btn-primary flex items-center gap-1">
                                <Download className="h-4 w-4" /> Unterschriebene Datei
                              </button>
                            )}
                          </div>
                          <div className="pt-2 border-t border-gray-200">
                            <p className="text-xs text-gray-500 mb-2">Neuen Vertrag senden (ersetzt den bisherigen Status):</p>
                            <div className="flex flex-wrap gap-2">
                              <select
                                value={selectedTemplateId}
                                onChange={(e) => setSelectedTemplateId(e.target.value)}
                                className="flex-1 text-sm border border-gray-200 rounded-lg px-2 py-1.5"
                              >
                                <option value="">Vorlage wählen…</option>
                                {contractTemplates.map((t) => (
                                  <option key={t.id} value={t.id}>{t.name}</option>
                                ))}
                              </select>
                              <button
                                onClick={handleSendContract}
                                disabled={!selectedTemplateId || sendingContract}
                                className="text-sm btn-secondary disabled:opacity-50 flex items-center gap-1"
                              >
                                {sendingContract ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
                                Senden
                              </button>
                            </div>
                          </div>
                        </div>
                      ) : contractTemplates.length === 0 ? (
                        <p className="text-sm text-gray-500">
                          Noch keine Vertragsvorlage vorhanden. Lade zuerst unter <strong>IJP Dokumentenservice → Vertragsvorlagen</strong> eine Vorlage hoch.
                        </p>
                      ) : (
                        <div className="space-y-2">
                          <p className="text-sm text-gray-600">Vorlage wählen – Name & Adresse werden automatisch eingetragen, der Bewerber erhält ein PDF zum Unterschreiben.</p>
                          <div className="flex flex-wrap gap-2">
                            <select
                              value={selectedTemplateId}
                              onChange={(e) => setSelectedTemplateId(e.target.value)}
                              className="flex-1 text-sm border border-gray-200 rounded-lg px-2 py-1.5"
                            >
                              <option value="">Vorlage wählen…</option>
                              {contractTemplates.map((t) => (
                                <option key={t.id} value={t.id}>{t.name}</option>
                              ))}
                            </select>
                            <button
                              onClick={handleSendContract}
                              disabled={!selectedTemplateId || sendingContract}
                              className="text-sm btn-primary disabled:opacity-50 flex items-center gap-1"
                            >
                              {sendingContract ? <Loader2 className="h-4 w-4 animate-spin" /> : <Upload className="h-4 w-4" />}
                              Vertrag senden
                            </button>
                          </div>
                        </div>
                      )}
                    </div>

                    {/* Arbeitgeber zuteilen (intern) */}
                    <div className="bg-gray-50 rounded-xl p-4">
                      <h3 className="font-bold text-gray-900 flex items-center gap-2 mb-2">
                        <Building2 className="h-5 w-5 text-primary-600" />
                        Arbeitgeber (intern)
                      </h3>
                      <p className="text-xs text-gray-500 mb-2">Zur internen Nachverfolgung – nur für IJP sichtbar, nicht für den Bewerber.</p>
                      <select
                        className="input-styled"
                        value={requestDetails.request.assigned_betrieb_id ?? ''}
                        disabled={assigningBetrieb}
                        onChange={(e) => handleAssignBetrieb(e.target.value)}
                      >
                        <option value="">— Kein Arbeitgeber zugeteilt —</option>
                        {betriebe.map((b) => (
                          <option key={b.id} value={b.id}>{b.name}</option>
                        ))}
                      </select>
                      {betriebe.length === 0 && (
                        <p className="text-xs text-gray-400 mt-1">Noch keine Betriebe im CRM angelegt.</p>
                      )}
                      <label className="flex items-center gap-2 mt-3 text-sm text-gray-700 cursor-pointer">
                        <input
                          type="checkbox"
                          className="h-4 w-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                          checked={!!requestDetails.request.worked_at_employer_before}
                          disabled={savingWorkedBefore}
                          onChange={(e) => handleWorkedBefore(e.target.checked)}
                        />
                        War bereits bei diesem Arbeitgeber
                      </label>
                      <p className="text-xs text-gray-400 mt-1">Für den Arbeitgeber im Firmen-Link sichtbar.</p>
                    </div>
                  </div>

                  {/* Rechte Spalte */}
                  <div className="space-y-6 min-w-0">
                    {/* Auftrag-Info */}
                    <div className="bg-gray-50 rounded-xl p-4">
                      <h3 className="font-bold text-gray-900 mb-3">Auftragsdetails</h3>
                      <div className="space-y-2 text-sm">
                        <p><strong>Erstellt:</strong> {formatDateTime(requestDetails.request.created_at)}</p>
                        <p><strong>Aktualisiert:</strong> {formatDateTime(requestDetails.request.updated_at)}</p>
                        {requestDetails.request.preferred_location && (
                          <p><strong>Bevorzugte Region:</strong> {requestDetails.request.preferred_location}</p>
                        )}
                        {requestDetails.request.notes && (
                          <div className="mt-2 p-2 bg-white rounded">
                            <p className="text-gray-500 text-xs mb-1">Notizen vom Bewerber:</p>
                            <p>{requestDetails.request.notes}</p>
                          </div>
                        )}
                      </div>
                    </div>
                    
                    {/* Vermittlungs-Daten */}
                    <div className="bg-purple-50 rounded-xl p-4 border border-purple-200">
                      <h3 className="font-bold text-gray-900 mb-3">🏢 Vermittlung an Firma</h3>
                      <div className="space-y-3">
                        <div>
                          <label className="label text-sm">Firmenname</label>
                          <input
                            type="text"
                            className="input-styled"
                            placeholder="z.B. Musterfirma GmbH"
                            value={matchedCompanyName}
                            onChange={(e) => setMatchedCompanyName(e.target.value)}
                          />
                        </div>
                        <div>
                          <label className="label text-sm">Stellentitel</label>
                          <input
                            type="text"
                            className="input-styled"
                            placeholder="z.B. Erntehelfer"
                            value={matchedJobTitle}
                            onChange={(e) => setMatchedJobTitle(e.target.value)}
                          />
                        </div>
                        <div className="grid grid-cols-2 gap-2">
                          <div>
                            <label className="label text-sm">Interviewtermin</label>
                            <input
                              type="date"
                              className="input-styled"
                              value={interviewDate}
                              onChange={(e) => setInterviewDate(e.target.value)}
                            />
                          </div>
                          <div>
                            <label className="label text-sm">Vertragsdatum</label>
                            <input
                              type="date"
                              className="input-styled"
                              value={contractDate}
                              onChange={(e) => setContractDate(e.target.value)}
                            />
                          </div>
                        </div>
                        {(newStatus === 'travel_dates_set' || newPublicStatus === 'travel_dates_set') && (
                          <div>
                            <label className="label text-sm">Reisedatum</label>
                            <input
                              type="date"
                              className="input-styled"
                              value={travelDate}
                              onChange={(e) => setTravelDate(e.target.value)}
                            />
                          </div>
                        )}
                        <div>
                          <label className="label text-sm">Interview-Link (Zoom/Teams/Meet)</label>
                          <input
                            type="url"
                            className="input-styled"
                            placeholder="https://zoom.us/j/... oder https://teams.microsoft.com/..."
                            value={interviewLink}
                            onChange={(e) => setInterviewLink(e.target.value)}
                          />
                          <p className="text-xs text-gray-500 mt-1">Der Bewerber sieht diesen Link in seiner Übersicht</p>
                        </div>
                        {(requestDetails.request.matched_company_name || requestDetails.request.matched_job_title || requestDetails.request.interview_link) && (
                          <div className="p-2 bg-white rounded text-sm">
                            <p className="text-gray-500 text-xs mb-1">Gespeicherte Daten:</p>
                            {requestDetails.request.matched_company_name && (
                              <p>📍 <strong>{requestDetails.request.matched_company_name}</strong></p>
                            )}
                            {requestDetails.request.matched_job_title && (
                              <p>💼 {requestDetails.request.matched_job_title}</p>
                            )}
                            {requestDetails.request.interview_date && (
                              <p>📅 Interview: {formatDate(requestDetails.request.interview_date)}</p>
                            )}
                            {requestDetails.request.interview_link && (
                              <p>🔗 <a href={requestDetails.request.interview_link} target="_blank" rel="noopener noreferrer" className="text-primary-600 hover:underline">Interview-Link</a></p>
                            )}
                            {requestDetails.request.contract_date && (
                              <p>📄 Vertrag: {formatDate(requestDetails.request.contract_date)}</p>
                            )}
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Datenschutz */}
                    <div className="bg-green-50 rounded-xl p-4 border border-green-200">
                      <h3 className="font-bold text-gray-900 mb-2 flex items-center gap-2">
                        <Shield className="h-5 w-5 text-green-600" />
                        Datenschutz-Zustimmung
                      </h3>
                      <p className="text-sm text-green-700">
                        ✓ Zustimmung erteilt am {formatDateTime(requestDetails.request.privacy_consent_date)}
                      </p>
                    </div>

                    {/* Status ändern */}
                    <div className="bg-primary-50 rounded-xl p-4 border-2 border-primary-200">
                      <h3 className="font-bold text-gray-900 mb-3">Status verwalten</h3>
                      
                      {/* Aktueller Status */}
                      <div className="mb-4 p-3 bg-white rounded-lg space-y-2">
                        <div>
                          <p className="text-xs text-gray-500 mb-1">Interner Status:</p>
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className={`px-3 py-1 rounded-full text-sm font-medium border ${
                              statusColors[statusOptions.find(s => s.value === requestDetails.request.status)?.color ?? 'gray'] || statusColors.gray
                            }`}>
                              {statusOptions.find(s => s.value === requestDetails.request.status)?.is_internal && '🔒 '}
                              {statusOptions.find(s => s.value === requestDetails.request.status)?.label || requestDetails.request.status}
                            </span>
                            {statusOptions.find(s => s.value === requestDetails.request.status)?.is_internal && (
                              <span className="text-xs bg-gray-200 text-gray-600 px-2 py-0.5 rounded font-medium">Intern</span>
                            )}
                          </div>
                        </div>
                        <div>
                          <p className="text-xs text-gray-500 mb-1">{requestDetails.request.position_type === 'studentenferienjob' ? 'Studentensicht' : 'Bewerbersicht'}:</p>
                          {requestDetails.request.public_status ? (
                            <span className={`px-3 py-1 rounded-full text-sm font-medium border ${
                              statusColors[statusOptions.find(s => s.value === requestDetails.request.public_status)?.color ?? 'blue'] || statusColors.blue
                            }`}>
                              {requestDetails.request.public_status_label || requestDetails.request.public_status}
                            </span>
                          ) : (
                            <span className="text-xs text-gray-400 italic">
                              {(() => {
                                const viewer = requestDetails.request.position_type === 'studentenferienjob' ? 'Student' : 'Bewerber';
                                return statusOptions.find(s => s.value === requestDetails.request.status)?.is_internal
                                  ? `${viewer} sieht: "In Bearbeitung"`
                                  : `${viewer} sieht den internen Status`;
                              })()}
                            </span>
                          )}
                        </div>
                      </div>
                      
                      {/* Status Workflow Info */}
                      <div className="mb-4 p-3 bg-white rounded-lg border-l-4 border-l-blue-500">
                        <p className="text-xs text-gray-500 mb-2">Workflow-Reihenfolge:</p>
                        <div className="flex flex-wrap gap-1 text-xs">
                          <span className="text-yellow-600">Eingereicht</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-blue-600">IJP prüft</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-indigo-600">Jobsuche</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-purple-600">An Firma</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-indigo-600">Interview</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-orange-600">Vertrag</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-green-600">Vermittelt</span>
                        </div>
                        <div className="flex flex-wrap gap-1 text-xs mt-2 pt-2 border-t border-gray-100">
                          <span className="text-gray-400">🔒 Intern:</span>
                          <span className="text-orange-600">Unterlagen DE</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-blue-600">ZAV beantragt</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-indigo-600">ZAV abgeschl.</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-purple-600">Botschaftstermin</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-green-600">Visum</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-orange-600">Reisedaten</span>
                          <span className="text-gray-400">→</span>
                          <span className="text-green-600">Angereist</span>
                        </div>
                      </div>
                      
                      <div className="space-y-3">
                        <div>
                          <label className="label text-sm">Interner Status (nur Admin)</label>
                          <div className="relative">
                            <select
                              className="input-styled appearance-none pr-10"
                              value={newStatus}
                              onChange={(e) => setNewStatus(e.target.value)}
                            >
                              {statusOptions.map((status) => (
                                <option key={status.value} value={status.value}>
                                  {status.is_internal ? `🔒 ${status.label}` : status.label}
                                </option>
                              ))}
                            </select>
                            <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
                          </div>
                        </div>

                        {/* Öffentlicher Status - was der Student sieht */}
                        <div className="border border-blue-200 rounded-lg p-3 bg-blue-50">
                          <label className="label text-sm text-blue-800 font-semibold">
                            Öffentlicher Status ({requestDetails.request.position_type === 'studentenferienjob' ? 'Studentensicht' : 'Bewerbersicht'})
                          </label>
                          <p className="text-xs text-blue-600 mb-2">
                            Wird dem Bewerber angezeigt – unabhängig vom internen Status.
                          </p>
                          <div className="relative">
                            <select
                              className="input-styled appearance-none pr-10"
                              value={newPublicStatus}
                              onChange={(e) => setNewPublicStatus(e.target.value)}
                            >
                              <option value="">— Kein öffentlicher Status (Standard) —</option>
                              {statusOptions
                                .filter(s => !s.is_internal)
                                .map((status) => (
                                  <option key={status.value} value={status.value}>{status.label}</option>
                                ))}
                            </select>
                            <ChevronDown className="absolute right-3 top-1/2 -translate-y-1/2 h-5 w-5 text-gray-400 pointer-events-none" />
                          </div>
                          {newPublicStatus && (
                            <p className="text-xs text-blue-700 mt-1">
                              {requestDetails.request.position_type === 'studentenferienjob' ? 'Student' : 'Bewerber'} sieht: <strong>{statusOptions.find(s => s.value === newPublicStatus)?.label}</strong>
                            </p>
                          )}
                        </div>

                        <div>
                          <label className="label text-sm">Admin-Notizen (intern)</label>
                          <textarea
                            className="input-styled"
                            rows={3}
                            placeholder="z.B. An Firma XY gesendet am..."
                            value={adminNotes}
                            onChange={(e) => setAdminNotes(e.target.value)}
                          />
                        </div>
                        
                        <button
                          onClick={handleStatusChange}
                          disabled={changingStatus}
                          className="btn-primary w-full flex items-center justify-center gap-2 disabled:opacity-50"
                        >
                          {changingStatus ? (
                            <Loader2 className="h-5 w-5 animate-spin" />
                          ) : (
                            <CheckCircle className="h-5 w-5" />
                          )}
                          Speichern
                        </button>
                      </div>
                    </div>
                    
                    {/* Schnellaktionen */}
                    <div className="bg-gray-50 rounded-xl p-4">
                      <h3 className="font-bold text-gray-900 mb-3">Schnellaktionen</h3>
                      <div className="grid grid-cols-2 gap-2">
                        <button
                          onClick={() => { setNewStatus('ijp_review'); }}
                          className="p-2 text-xs bg-blue-100 hover:bg-blue-200 text-blue-800 rounded-lg transition-colors"
                        >
                          ✓ Prüfung starten
                        </button>
                        <button
                          onClick={() => { setNewStatus('ijp_approved'); }}
                          className="p-2 text-xs bg-green-100 hover:bg-green-200 text-green-800 rounded-lg transition-colors"
                        >
                          ✓ Freigeben
                        </button>
                        <button
                          onClick={() => { setNewStatus('searching'); }}
                          className="p-2 text-xs bg-indigo-100 hover:bg-indigo-200 text-indigo-800 rounded-lg transition-colors"
                        >
                          🔍 Jobsuche starten
                        </button>
                        <button
                          onClick={() => { setNewStatus('sent_to_company'); }}
                          className="p-2 text-xs bg-purple-100 hover:bg-purple-200 text-purple-800 rounded-lg transition-colors"
                        >
                          📧 An Firma senden
                        </button>
                        <button
                          onClick={() => { setNewStatus('interview_scheduled'); }}
                          className="p-2 text-xs bg-indigo-100 hover:bg-indigo-200 text-indigo-800 rounded-lg transition-colors"
                        >
                          📅 Interview planen
                        </button>
                        <button
                          onClick={() => { setNewStatus('contract_sent'); }}
                          className="p-2 text-xs bg-orange-100 hover:bg-orange-200 text-orange-800 rounded-lg transition-colors"
                        >
                          📄 Vertrag senden
                        </button>
                        <button
                          onClick={() => { setNewStatus('placed'); }}
                          className="p-2 text-xs bg-green-100 hover:bg-green-200 text-green-800 rounded-lg transition-colors"
                        >
                          🎉 Vermittelt
                        </button>
                        <button
                          onClick={() => { setNewStatus('on_hold'); }}
                          className="p-2 text-xs bg-orange-100 hover:bg-orange-200 text-orange-800 rounded-lg transition-colors"
                        >
                          ⏸️ Pausieren
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              </>
            ) : null}
          </div>
        </div>
      )}
    </div>
  );
}
