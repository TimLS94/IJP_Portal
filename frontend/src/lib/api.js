import axios from 'axios';

// API URL - für Server und Client
const API_URL = process.env.NEXT_PUBLIC_API_URL || 'https://ijp-portal.onrender.com/api/v1';

// Wandelt relative Datei-URLs (/api/v1/files/...) in absolute Backend-URLs um.
// Absolute URLs (http...) und leere Werte bleiben unverändert.
export const resolveFileUrl = (url) => {
  if (!url) return url;
  if (/^https?:\/\//i.test(url)) return url;
  const origin = API_URL.replace(/\/api\/v1\/?$/, '');
  return url.startsWith('/') ? `${origin}${url}` : `${origin}/${url}`;
};

const api = axios.create({
  baseURL: API_URL,
  // Sicherheitsnetz: hängt eine Anfrage (z.B. Upload/Parsing), soll sie als
  // sauberer Fehler enden statt als endloser Spinner ("Seite lädt nicht").
  timeout: 60000,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Request Interceptor - Token hinzufügen
api.interceptors.request.use(
  (config) => {
    // "Auf-Behalf"-Session (Partner füllt Studenten-Profil): sessionStorage-Token
    // (isoliert pro Tab) hat Vorrang, sonst normaler localStorage-Login-Token.
    let token = null;
    try { if (typeof window !== 'undefined') token = window.sessionStorage.getItem('token'); } catch { /* ignore */ }
    if (!token) { try { if (typeof window !== 'undefined') token = window.localStorage.getItem('token'); } catch { /* ignore */ } }
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response Interceptor - Fehlerbehandlung
api.interceptors.response.use(
  (response) => response,
  (error) => {
    // Bei 401 nur umleiten wenn es NICHT der Login-Endpoint ist
    // (Login-Fehler sollen als Toast angezeigt werden, nicht umleiten)
    const isLoginRequest = error.config?.url?.includes('/auth/login');
    
    if (error.response?.status === 401 && !isLoginRequest) {
      localStorage.removeItem('token');
      localStorage.removeItem('user');
      window.location.href = '/login';
    }
    return Promise.reject(error);
  }
);

// Auth API
export const authAPI = {
  register: (data) => api.post('/auth/register', data),
  registerApplicant: (data, firstName, lastName, sourceToken = null, portal = null) => {
    let url = `/auth/register/applicant?first_name=${firstName}&last_name=${lastName}`;
    if (sourceToken) url += `&source_token=${encodeURIComponent(sourceToken)}`;
    if (portal) url += `&portal=${encodeURIComponent(portal)}`;
    return api.post(url, data);
  },
  registerCompany: (userData, companyData, inviteToken = null) =>
    api.post('/auth/register/company', { user_data: userData, company_data: companyData, invite_token: inviteToken }),
  updateLanguage: (language) => api.put('/auth/language', { language }),
  login: (email, password) => {
    const formData = new FormData();
    formData.append('username', email);
    formData.append('password', password);
    return api.post('/auth/login', formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    });
  },
  getMe: () => api.get('/auth/me'),
  // Zwei-Faktor-Anmeldung (nur Admins)
  mfaSetup: (mfaToken) => api.post('/auth/mfa/setup', { mfa_token: mfaToken }),
  mfaEnable: (mfaToken, code) => api.post('/auth/mfa/enable', { mfa_token: mfaToken, code }),
  mfaVerify: (mfaToken, code) => api.post('/auth/mfa/verify', { mfa_token: mfaToken, code }),
  mfaStatus: () => api.get('/auth/mfa/status'),
  mfaRegenerateBackupCodes: (code) => api.post('/auth/mfa/backup-codes', { code }),
  // E-Mail-Präferenzen
  getEmailPreferences: () => api.get('/auth/email-preferences'),
  updateEmailPreferences: (data) => api.put('/auth/email-preferences', data),
  // Google OAuth
  getGoogleConfig: () => api.get('/auth/google/config'),
  /**
   * @param {string} credential
   * @param {boolean} [acceptedPrivacy]
   * @param {string | null} [sourceToken]
   */
  /**
   * @param {string} credential
   * @param {boolean} [acceptedPrivacy]
   * @param {string|null} [sourceToken]
   * @param {string|null} [portal]
   */
  googleLogin: (credential, acceptedPrivacy = false, sourceToken = null, portal = null) => api.post('/auth/google/login', { credential, accepted_privacy: acceptedPrivacy, source_token: sourceToken, portal }),
};

// Applicant API
export const applicantAPI = {
  getProfile: () => api.get('/applicants/me'),
  createProfile: (data) => api.post('/applicants/me', data),
  updateProfile: (data) => api.put('/applicants/me', data),
  getApplicant: (id) => api.get(`/applicants/${id}`),
  // CV Parsing - extrahiert Daten aus Lebenslauf
  parseCV: (formData) => api.post('/applicants/parse-cv', formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  }),
};

// Billing / Premium-Abo (Stripe)
export const billingAPI = {
  getStatus: () => api.get('/billing/status'),
  createCheckout: () => api.post('/billing/checkout'),
  openPortal: () => api.post('/billing/portal'),
  // Einmalzahlung (ohne Premium): Stelle boostern / hervorheben. kind = 'boost' | 'feature'
  createPromotionCheckout: (jobId, kind) => api.post('/billing/promotion-checkout', { job_id: jobId, kind }),
};

// Company API
export const companyAPI = {
  getProfile: () => api.get('/companies/me'),
  requestPremiumInterest: (message) => api.post('/companies/me/premium-interest', { message: message || null }),
  createProfile: (data) => api.post('/companies/me', data),
  updateProfile: (data) => api.put('/companies/me', data),
  getCompany: (id) => api.get(`/companies/${id}`),
  // Mitglieder-Verwaltung
  getMembers: () => api.get('/company/members'),
  addMember: (data) => api.post('/company/members', data),
  updateMember: (id, data) => api.put(`/company/members/${id}`, data),
  removeMember: (id) => api.delete(`/company/members/${id}`),
  getMemberRoles: () => api.get('/company/members/roles'),
  // Absage-E-Mail Einstellungen
  getRejectionSettings: () => api.get('/companies/me/rejection-settings'),
  updateRejectionSettings: (data) => api.put('/companies/me/rejection-settings', data),
  resetRejectionSettings: () => api.post('/companies/me/rejection-settings/reset'),
  // Bewerber-Digest Einstellungen
  getDigestSettings: () => api.get('/companies/me/digest-settings'),
  updateDigestSettings: (data) => api.put('/companies/me/digest-settings', data),

  getNotificationSettings: () => api.get('/companies/me/notification-settings'),
  updateNotificationSettings: (data) => api.put('/companies/me/notification-settings', data),
  getIjpManaged: () => api.get('/companies/me/ijp-managed'),
  setIjpManaged: (allowed) => api.put('/companies/me/ijp-managed', { allowed }),
  // Score-Filter Einstellungen (ersetzt Auto-Ablehnung)
  getScoreFilterSettings: () => api.get('/companies/me/score-filter-settings'),
  updateScoreFilterSettings: (data) => api.put('/companies/me/score-filter-settings', data),
  // Legacy (für Abwärtskompatibilität)
  getAutoRejectSettings: () => api.get('/companies/me/auto-reject-settings'),
  updateAutoRejectSettings: (data) => api.put('/companies/me/auto-reject-settings', data),
  // Logo
  uploadLogo: (formData) => api.post('/companies/me/logo', formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  deleteLogo: () => api.delete('/companies/me/logo'),
};

// Jobs API
export const jobsAPI = {
  list: (params) => api.get('/jobs', { params }),
  get: (id) => api.get(`/jobs/${id}`),
  getBySlug: (slugWithId) => api.get(`/jobs/by-slug/${slugWithId}`),  // SEO: Neuer Endpoint
  create: (data) => api.post('/jobs', data),
  update: (id, data) => api.put(`/jobs/${id}`, data),
  delete: (id, permanent = false, deletionReason = null, deletionReasonNote = null) => {
    const params = { permanent };
    if (deletionReason) params.deletion_reason = deletionReason;
    if (deletionReasonNote) params.deletion_reason_note = deletionReasonNote;
    return api.delete(`/jobs/${id}`, { params });
  },
  deletePermanent: (id) => api.delete(`/jobs/${id}/permanent`), // Löscht endgültig
  getMyJobs: () => api.get('/jobs/my/jobs'),
  getArchivedJobs: () => api.get('/jobs/my/jobs/archived'), // Archivierte Stellen
  reactivate: (id) => api.post(`/jobs/${id}/reactivate`), // Stelle reaktivieren
  // Matching Score für eine Stelle (für Bewerber)
  getMatchScore: (id) => api.get(`/jobs/${id}/match`),
  // Öffentliche Einstellungen (max_deadline_days etc.)
  getPublicSettings: () => api.get('/jobs/settings/public'),
  // SEO: Sitemap URLs
  getSitemapUrls: () => api.get('/jobs/sitemap/urls'),
  // Templates
  getTemplates: () => api.get('/jobs/templates'),
  getTemplate: (id) => api.get(`/jobs/templates/${id}`),
  createTemplate: (data) => api.post('/jobs/templates', data),
  updateTemplate: (id, data) => api.put(`/jobs/templates/${id}`, data),
  deleteTemplate: (id) => api.delete(`/jobs/templates/${id}`),
  // Keep Archived Flag
  setKeepArchived: (id, keepArchived) => api.put(`/jobs/${id}`, { keep_archived: keepArchived }),
  // Übersetzung (für Firmen)
  translate: (id, languages) => api.post(`/jobs/${id}/translate`, { languages }),
  translateText: (data) => api.post('/jobs/translate-text', data),
  aiGenerate: (prompt) => api.post('/jobs/ai-generate', { prompt }),
  getPromotionStatus: () => api.get('/jobs/promotions/status'),
  featureJob: (jobId) => api.post(`/jobs/${jobId}/feature`),
  boostJob: (jobId) => api.post(`/jobs/${jobId}/boost`),
  // Job Interactions (für Bewerber)
  likeJob: (id) => api.post(`/jobs/${id}/like`),
  reportJob: (id, reason, note) => api.post(`/jobs/${id}/report`, { reason, note }),
  getLikedJobs: () => api.get('/jobs/my/liked'),
  getJobInteraction: (id) => api.get(`/jobs/${id}/interaction`),
  trackExternalClick: (id) => api.post(`/jobs/${id}/external-click`),
  trackContactClick: (id, type) => api.post(`/jobs/${id}/contact-click`, null, { params: { type } }),
  // Google Indexing
  reindexAll: () => api.post('/jobs/admin/reindex-all'),
};

// Applications API
export const applicationsAPI = {
  create: (data) => api.post('/applications', data),
  getMyApplications: () => api.get('/applications/my'),
  getCompanyApplications: (includeFiltered = false) => api.get('/applications/company', { params: { include_filtered: includeFiltered } }),
  getFilteredApplications: () => api.get('/applications/company', { params: { include_filtered: true } }),
  update: (id, data) => api.put(`/applications/${id}`, data),
  withdraw: (id) => api.delete(`/applications/${id}`),
  // Neu: Voraussetzungen prüfen
  checkRequirements: (jobId) => api.get(`/applications/check-requirements/${jobId}`),
  getStatusOptions: () => api.get('/applications/status-options'),
  // Firma: Bewerber-Details
  getApplicantDetails: (applicationId) => api.get(`/applications/company/${applicationId}/applicant-details`),
  // Firma: Matching Score für Bewerbung
  getMatchScore: (applicationId) => api.get(`/applications/company/${applicationId}/match`),
  // Firma: Dokumente anfordern
  requestDocuments: (applicationId, data) => api.post(`/applications/company/${applicationId}/request-documents`, data),
  // Bewerber: Angeforderte Dokumente abrufen
  getMyRequestedDocuments: () => api.get('/applications/my/requested-documents'),
  // Bewerber: Dokumente für Bewerbung freigeben
  shareDocuments: (applicationId, documentIds) => api.post(`/applications/my/${applicationId}/share-documents`, { document_ids: documentIds }),
  // Bewerber: Freigegebene Dokumente für Bewerbung abrufen
  getSharedDocuments: (applicationId) => api.get(`/applications/my/${applicationId}/shared-documents`),
  // Firma: Notizen bei Bewerbern
  getCompanyNotes: (applicationId) => api.get(`/applications/company/${applicationId}/notes`),
  updateCompanyNotes: (applicationId, notes) => api.put(`/applications/company/${applicationId}/notes`, { notes }),
};

// Documents API
export const documentsAPI = {
  upload: (file, documentType, description) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('document_type', documentType);
    if (description) formData.append('description', description);
    return api.post('/documents', formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    });
  },
  list: () => api.get('/documents'),
  download: (id) => api.get(`/documents/${id}/download`, { responseType: 'blob' }),
  delete: (id) => api.delete(`/documents/${id}`),
  getRequirements: (positionType) => api.get(`/documents/requirements/${positionType}`),
  getAllRequirements: () => api.get('/documents/requirements'),
  getStatus: () => api.get('/documents/status'),
};

// Helper zum Downloaden von Blobs
export const downloadBlob = (blob, filename) => {
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);
};

// Blog API
export const blogAPI = {
  // Öffentlich
  getCategories: () => api.get('/blog/categories'),
  getPosts: (params) => api.get('/blog/posts', { params }),
  getPost: (slug) => api.get(`/blog/posts/${slug}`),
  getFeaturedPosts: (limit = 3) => api.get('/blog/featured', { params: { limit } }),

  // Admin
  adminGetPosts: (params) => api.get('/blog/admin/posts', { params }),
  adminGetPost: (id) => api.get(`/blog/admin/posts/${id}`),
  adminCreatePost: (data) => api.post('/blog/admin/posts', data),
  adminUpdatePost: (id, data) => api.put(`/blog/admin/posts/${id}`, data),
  adminDeletePost: (id) => api.delete(`/blog/admin/posts/${id}`),
  adminTogglePublish: (id) => api.post(`/blog/admin/posts/${id}/toggle-publish`),
  adminAiGenerate: (language = 'de', category = '') => {
    const params = { language };
    if (category) params.category = category;
    return api.post('/blog/admin/ai-generate', null, { params });
  },
  
  // Bild-Upload
  uploadImage: (file) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post('/blog/admin/upload-image', formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    });
  },
};

// Insurance / Arbeitnehmer-Infos API
export const insuranceAPI = {
  // Öffentlich: Inhalte (getaggte Blogartikel + manuelle Links) für hub|krankenkasse
  getContent: (topic = 'hub', language = 'de') =>
    api.get('/insurance/content', { params: { topic, language } }),
  // Eingeloggt: zur Krankenkasse anmelden (gibt BARMER-Redirect-URL zurück)
  signup: (needs_embassy_proof, language = 'de') =>
    api.post('/insurance/signup', { needs_embassy_proof, language }),
  // Anonym (nur E-Mail, Double-Opt-In). 'website' = Honeypot (muss leer sein).
  signupEmail: (payload) => api.post('/insurance/signup-email', payload),
  // Double-Opt-In: E-Mail-Token bestätigen
  verifyEmail: (token) => api.post('/insurance/verify-email', { token }),
  // Tracking (öffentlich, anonym): Seitenaufrufe / Funktionsnutzung
  track: (event) => api.post('/insurance/track', { event }).catch(() => {}),
  // Admin
  adminGetSignups: (params) => api.get('/insurance/admin/signups', { params }),
  adminUpdateSignup: (id, data) => api.patch(`/insurance/admin/signups/${id}`, data),
  adminDeleteSignup: (id) => api.delete(`/insurance/admin/signups/${id}`),
  adminGetMetrics: () => api.get('/insurance/admin/metrics'),
  adminUploadDocument: (id, file) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post(`/insurance/admin/signups/${id}/document`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
};

// Notifications API
export const notificationsAPI = {
  getCount: () => api.get('/notifications/count'),
  getAll: (unreadOnly = false, limit = 50) => api.get('/notifications', { params: { unread_only: unreadOnly, limit } }),
  markAsRead: (id) => api.post(`/notifications/${id}/read`),
  markAllAsRead: () => api.post('/notifications/read-all'),
  delete: (id) => api.delete(`/notifications/${id}`),
};

// Account API
export const accountAPI = {
  forgotPassword: (email) => api.post('/account/forgot-password', { email }),
  resetPassword: (token, new_password) => api.post('/account/reset-password', { token, new_password }),
  verifyResetToken: (token) => api.get(`/account/verify-reset-token/${token}`),
  changePassword: (current_password, new_password) => api.post('/account/change-password', { current_password, new_password }),
  setPassword: (new_password) => api.post('/account/set-password', { new_password }),
  changeEmail: (new_email, password) => api.post('/account/change-email', { new_email, password }),
  deleteAccount: (password, confirmation) => api.post('/account/delete-account', { password, confirmation }),
  getAccountInfo: () => api.get('/account/me'),
  // Benachrichtigungseinstellungen
  getNotificationSettings: () => api.get('/auth/email-preferences'),
  updateNotificationSettings: (data) => api.put('/auth/email-preferences', data),
};

// Admin API
// IJP-Aufträge API
export const jobRequestsAPI = {
  // Bewerber
  getMyRequests: () => api.get('/job-requests/my'),
  getPrivacyText: (lang) => api.get('/job-requests/privacy-text', { params: lang ? { lang } : {} }),
  createRequests: (data) => api.post('/job-requests', data),
  cancelRequest: (id) => api.delete(`/job-requests/my/${id}`),
  // Admin
  getStatusOptions: () => api.get('/job-requests/admin/status-options'),
  getInviteSources: () => api.get('/job-requests/admin/invite-sources'),
  getNationalities: () => api.get('/job-requests/admin/nationalities'),
  listRequests: (params) => api.get('/job-requests/admin', { params, paramsSerializer: { indexes: null } }),
  getRequestDetails: (id) => api.get(`/job-requests/admin/${id}`),
  updateStatus: (id, data) => api.put(`/job-requests/admin/${id}/status`, data),
  assignBetrieb: (id, betriebId) => api.put(`/job-requests/admin/${id}/assign-betrieb`, { betrieb_id: betriebId }),
  setWorkedBefore: (id, workedBefore) => api.put(`/job-requests/admin/${id}/worked-before`, { worked_before: workedBefore }),
  requestDocuments: (id, data) => api.post(`/job-requests/admin/${id}/request-documents`, data),
  sendDocuments: (id, files, label, recipient) => {
    const formData = new FormData();
    Array.from(files).forEach((f) => formData.append('files', f));
    if (label) formData.append('document_label', label);
    if (recipient) formData.append('recipient', recipient);
    return api.post(`/job-requests/admin/${id}/send-document`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
    });
  },
  // Pro Student festlegen, wohin künftige Unterlagen gehen: 'partner' | 'student' | 'default'
  setDocumentRecipient: (id, recipient) =>
    api.post(`/job-requests/admin/${id}/document-recipient`, { recipient }),
  exportCSV: (params) => api.get('/job-requests/admin/export/csv', { params, responseType: 'blob' }),
  downloadDocuments: (id) => api.get(`/job-requests/admin/${id}/documents/download-all`, { responseType: 'blob' }),
};

// Firmen-Aufträge API
export const companyRequestsAPI = {
  getMyRequests: () => api.get('/company-requests/my'),
  create: (data) => api.post('/company-requests', data),
  get: (id) => api.get(`/company-requests/${id}`),
  update: (id, data) => api.put(`/company-requests/${id}`, data),
  cancel: (id) => api.delete(`/company-requests/${id}`),
  deletePermanent: (id) => api.delete(`/company-requests/${id}/permanent`),
  getTypes: () => api.get('/company-requests/options/types'),
  getStatuses: () => api.get('/company-requests/options/statuses'),
  // Admin
  adminGetAll: (params) => api.get('/company-requests/admin/all', { params }),
  adminGet: (id) => api.get(`/company-requests/admin/${id}`),
  adminUpdateStatus: (id, data) => api.put(`/company-requests/admin/${id}/status`, data),
};

// Interview/Termin API
export const interviewAPI = {
  // Firma: Termine vorschlagen (send_email=false um keine separate Email zu senden)
  propose: (data, sendEmail = true) => api.post('/interviews/propose', { ...data, send_email: sendEmail }),
  // Bewerber: Termin bestätigen
  /** @param {string | null} [message] */
  confirm: (interviewId, selectedDate, message = null) => api.post(`/interviews/${interviewId}/confirm`, { selected_date: selectedDate, message }),
  // Bewerber: Termine ablehnen (neue Termine anfordern)
  decline: (interviewId, reason) => api.post(`/interviews/${interviewId}/decline`, { reason }),
  // Termin absagen (für Firma UND Bewerber)
  cancel: (interviewId, reason) => api.post(`/interviews/${interviewId}/cancel`, { reason }),
  // Interviews für eine Bewerbung abrufen
  getForApplication: (applicationId) => api.get(`/interviews/application/${applicationId}`),
  // Offene Interviews abrufen (für Dashboard)
  getPending: () => api.get('/interviews/pending'),
  // Kombinierte Update-Email senden
  sendUpdateEmail: (data) => api.post('/interviews/send-update-email', data),
  update: (interviewId, data) => api.patch(`/interviews/${interviewId}`, data),
  // Kalender-Ansicht für Firma
  getCompanyCalendar: () => api.get('/interviews/company/calendar'),
  // ICS-Download für einen Termin
  downloadICS: (interviewId) => api.get(`/interviews/${interviewId}/calendar.ics`, { responseType: 'text' }),
};

// Alias für Kalender-Seite
export const interviewsAPI = interviewAPI;

export const adminAPI = {
  getStats: (days = 7) => api.get('/admin/stats', { params: { days } }),
  // Loest absichtlich einen 500er aus, um den Telegram-Fehler-Alert zu testen.
  testAlert: () => api.post('/admin/_test-alert'),
  listEmailSuppressions: () => api.get('/admin/email-suppressions'),
  addEmailSuppression: (email, reason) => api.post('/admin/email-suppressions', { email, reason }),
  deleteEmailSuppression: (id) => api.delete(`/admin/email-suppressions/${id}`),
  getAiUsage: () => api.get('/admin/ai-usage'),
  getPremiumCancellations: (limit = 50) => api.get('/admin/premium-cancellations', { params: { limit } }),
  getSubscriptionStats: () => api.get('/admin/subscription-stats'),
  getPromotions: (params = {}) => api.get('/admin/promotions', { params }),
  getFeaturedJobs: () => api.get('/admin/featured-jobs'),
  getEmailStats: (days = 30) => api.get('/admin/email-stats', { params: { days } }),
  getColdOutreachStats: (days = 30) => api.get('/admin/cold-outreach-stats', { params: { days } }),
  getTimeline: (days = 30) => api.get('/admin/timeline', { params: { days } }),
  /** @param {string | null} [reason] */
  getArchivedJobs: (reason = null) => api.get('/admin/archived-jobs', { params: reason ? { reason } : {} }),
  // Feature Flags & Einstellungen
  getFeatureFlags: () => api.get('/admin/settings/feature-flags'),
  getSettings: () => api.get('/admin/settings'),
  sendUserMessage: (applicantId, data) => api.post(`/admin/applicants/${applicantId}/message`, data),
  // Managed Service / Job-Import
  listAllCompanies: () => api.get('/admin/companies/list'),
  setCompanyIjpManaged: (companyId, allowed) => api.patch(`/admin/companies/${companyId}/ijp-managed`, { allowed }),
  importJobFromUrl: (url, companyId) => api.post('/admin/jobs/import-from-url', { url, company_id: companyId }),
  setSetting: (key, value) => api.put(`/admin/settings/${key}`, { value }),
  setFeatureFlag: (key, value) => api.put(`/admin/settings/${key}`, { value }),
  getArchiveDeletionPreview: (days) => api.get('/admin/settings/archive-deletion-preview', { params: { days } }),
  // Pflicht-Dokumente pro Stellenart
  getDocumentRequirements: () => api.get('/admin/document-requirements'),
  updateDocumentRequirements: (overrides) => api.put('/admin/document-requirements', { overrides }),
  // E-Mail Benachrichtigungen
  triggerDigest: () => api.post('/admin/email/trigger-digest'),
  getEmailTemplates: () => api.get('/admin/email/templates'),
  listUsers: (params) => api.get('/admin/users', { params }),
  toggleUserActive: (id) => api.put(`/admin/users/${id}/toggle-active`),
  toggleCompanyPremium: (userId) => api.put(`/admin/users/${userId}/toggle-premium`),
  resetCompanyStripe: (userId) => api.post(`/admin/users/${userId}/reset-stripe`),
  createAdmin: (data) => api.post('/admin/users/create-admin', data),
  deleteUser: (id) => api.delete(`/admin/users/${id}`),
  listJobs: (params) => api.get('/admin/jobs', { params }),
  deleteJob: (id) => api.delete(`/admin/jobs/${id}`),
  // Erweiterte Bewerbungsverwaltung
  listApplications: (params) => api.get('/admin/applications', { params }),
  getApplicationDetails: (id) => api.get(`/admin/applications/${id}`),
  getApplicationMatchBreakdown: (id) => api.get(`/admin/applications/${id}/match-breakdown`),
  updateApplicationStatus: (id, data) => api.put(`/admin/applications/${id}/status`, data),
  exportApplicationsCSV: (params) => api.get('/admin/applications/export/csv', { params, responseType: 'blob' }),
  getInviteSources: () => api.get('/admin/applications/invite-sources'),
  // Bewerber
  listApplicants: (params) => api.get('/admin/applicants', { params }),
  updateApplicantSource: (id, inviteSource) => api.patch(`/admin/applicants/${id}/source`, { invite_source: inviteSource }),
  updateApplicantPortal: (id, portal) => api.patch(`/admin/applicants/${id}/portal`, { portal }),
  getApplicantOnbehalf: (id) => api.post(`/admin/applicants/${id}/onbehalf`),
  setPartnerEdit: (id, allowed) => api.patch(`/admin/applicants/${id}/partner-edit`, { allowed }),
  getApplicantDocuments: (id) => api.get(`/admin/applicants/${id}/documents`),
  downloadAllDocuments: (id) => api.get(`/admin/applicants/${id}/documents/download-all`, { responseType: 'blob' }),
  
  // DSGVO / Datenschutz
  gdprExportData: (userId) => api.get(`/admin/gdpr/export/${userId}`),
  gdprDeleteData: (userId, deleteDocuments = true) => api.delete(`/admin/gdpr/data/${userId}`, { params: { delete_documents: deleteDocuments } }),
  gdprGetDocuments: (userId) => api.get(`/admin/gdpr/documents/${userId}`),
  
  // Vertrieb / Sales
  parseEmailCSV: (file) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post('/sales/parse-csv', formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    });
  },
  sendSalesEmails: (data) => api.post('/sales/send', data),
  sendTestEmail: (data) => api.post('/sales/send-test', data),
  gdprDeleteDocument: (documentId) => api.delete(`/admin/gdpr/documents/${documentId}`),
  
  // Anabin Uni-Verifizierung
  getAnabinStudents: (params) => api.get('/anabin/students-to-verify', { params }),
  searchAnabin: (applicantId) => api.get(`/anabin/search/${applicantId}`),
  autoVerifyAnabin: (applicantId) => api.post(`/anabin/auto-verify/${applicantId}`),
  verifyAnabin: (data) => api.post('/anabin/verify', data),
  // Anabin PDF-Abruf
  getAnabinPdfStatus: (applicantId) => api.get(`/anabin/pdf-status/${applicantId}`),
  getAnabinPdf: (applicantId, refresh = false) => api.get(`/anabin/pdf/${applicantId}${refresh ? '?refresh=true' : ''}`, { responseType: 'blob' }),
  fetchAnabinPdfDirect: (universityName, country = "Usbekistan") => api.post(`/anabin/fetch-pdf?university_name=${encodeURIComponent(universityName)}&country=${encodeURIComponent(country)}`, {}, { responseType: 'blob' }),
  getCachedPdfs: () => api.get('/anabin/cached-pdfs'),
  // Anabin Datenbank-Scraper
  getAnabinDatabaseInfo: () => api.get('/anabin/database/info'),
  getAnabinScrapeStatus: () => api.get('/anabin/database/scrape-status'),
  startAnabinScrape: (data) => api.post('/anabin/database/scrape', data),
  cancelAnabinScrape: () => api.post('/anabin/database/scrape-cancel'),
  reloadAnabinDatabase: () => api.post('/anabin/database/reload'),
  
  // Job Translation & Editing
  translateJob: (jobId, languages, sourceLang = 'de') => api.post(`/admin/jobs/${jobId}/translate`, { languages, source_lang: sourceLang }),
  getJobTranslationStatus: (jobId) => api.get(`/admin/jobs/${jobId}/translation-status`),
  getJob: (jobId) => api.get(`/admin/jobs/${jobId}`),
  updateJob: (jobId, data) => api.put(`/admin/jobs/${jobId}`, data),
  
  // Premium: Hervorgehobene Anzeigen
  toggleFeaturedJob: (jobId, data) => api.put(`/admin/jobs/${jobId}/featured`, data),
  listFeaturedJobs: () => api.get('/admin/jobs/featured'),
  
  // Einladungs-Tokens für Firmen
  listInviteTokens: () => api.get('/admin/invite-tokens'),
  createInviteToken: (data) => api.post('/admin/invite-tokens', data),
  deleteInviteToken: (id) => api.delete(`/admin/invite-tokens/${id}`),
  toggleInviteToken: (id) => api.put(`/admin/invite-tokens/${id}/toggle`),
  
  // Bewerber-Einladungen (mit Quellen-Tracking)
  listApplicantInvites: () => api.get('/admin/applicant-invites'),
  createApplicantInvite: (data) => api.post('/admin/applicant-invites', data),
  deleteApplicantInvite: (id) => api.delete(`/admin/applicant-invites/${id}`),
  toggleApplicantInvite: (id) => api.put(`/admin/applicant-invites/${id}/toggle`),
  getApplicantInviteApplicants: (id) => api.get(`/admin/applicant-invites/${id}/applicants`),
  exportApplicantsCSV: () => api.get('/admin/applicants/export/csv', { responseType: 'blob' }),
  
  // Gemeldete Stellen (Job Reports)
  getJobReports: () => api.get('/admin/job-reports'),
  dismissJobReport: (id) => api.delete(`/admin/job-reports/${id}`),
  
  // Cold Outreach E-Mails
  sendColdOutreachEmail: (data) => api.post('/admin/cold-outreach/send', data),
  getColdOutreachConfig: () => api.get('/admin/cold-outreach/config'),
  checkColdOutreachRecipients: (emails) => api.post('/admin/cold-outreach/check-recipients', { emails }),
  searchColdOutreachContacts: (search = '', limit = 100) => api.get('/admin/cold-outreach/contacts', { params: { search, limit } }),
  importSentColdOutreach: (data) => api.post('/admin/cold-outreach/import-sent', data),

  // Facebook Gruppen & Posts
  getFacebookGroups: (cluster) => api.get('/facebook/groups', { params: cluster ? { cluster } : {} }),
  getFacebookGroupClusters: () => api.get('/facebook/groups/clusters'),
  createFacebookGroup: (data) => api.post('/facebook/groups', data),
  updateFacebookGroup: (id, data) => api.put(`/facebook/groups/${id}`, data),
  deleteFacebookGroup: (id) => api.delete(`/facebook/groups/${id}`),
  
  getFacebookTemplates: (category) => api.get('/facebook/templates', { params: category ? { category } : {} }),
  createFacebookTemplate: (data) => api.post('/facebook/templates', data),
  updateFacebookTemplate: (id, data) => api.put(`/facebook/templates/${id}`, data),
  deleteFacebookTemplate: (id) => api.delete(`/facebook/templates/${id}`),
  
  getFacebookPosts: (favoritesOnly, kind) => api.get('/facebook/posts', { params: { favorites_only: favoritesOnly || false, ...(kind ? { kind } : {}) } }),
  createFacebookPost: (data) => api.post('/facebook/posts', data),
  // Boost-Stellen -> FB-Post (DE/ES)
  getBoostedJobPosts: () => api.get('/facebook/boosted-jobs'),
  // Aktive Stellen ohne aktiven Boost (zum manuellen Antriggern im Vertrieb)
  getOtherJobsForBoost: (params = {}) => api.get('/facebook/boosted-jobs/other', { params }),
  generateBoostedJobPost: (jobId) => api.post(`/facebook/boosted-jobs/${jobId}/generate`),
  sendBoostEmails: (jobId) => api.post(`/facebook/boosted-jobs/${jobId}/send-emails`),
  previewBoostRecipients: (jobId) => api.get(`/facebook/boosted-jobs/${jobId}/preview-recipients`),
  boostDigestPreview: (jobIds = []) => {
    const p = new URLSearchParams();
    (jobIds || []).forEach((id) => p.append('job_ids', String(id)));
    const qs = p.toString();
    return api.get(`/facebook/boost-digest/preview${qs ? `?${qs}` : ''}`);
  },
  sendBoostDigest: (jobIds = []) => api.post('/facebook/boost-digest/send', { job_ids: jobIds || [] }),
  updateFacebookPost: (id, data) => api.put(`/facebook/posts/${id}`, data),
  deleteFacebookPost: (id) => api.delete(`/facebook/posts/${id}`),
  markFacebookPostUsed: (id) => api.post(`/facebook/posts/${id}/use`),
  
  getFacebookLogs: (limit) => api.get('/facebook/logs', { params: { limit: limit || 100 } }),
  createFacebookLog: (data) => api.post('/facebook/logs', data),
  getFacebookStats: () => api.get('/facebook/stats'),
  
  // Facebook Page API (direkt über offizielle API posten)
  getFacebookPageStatus: () => api.get('/facebook/page/status'),
  getFacebookPageInfo: () => api.get('/facebook/page/info'),
  postToFacebookPage: (message, comments = [], link = null) => 
    api.post('/facebook/page/post', { message, comments, link }),
};

// Telegram-Bot API (Admin)
export const telegramAPI = {
  getInfo: () => api.get('/telegram/info'), // öffentlich: Bot-Link
  getStatus: () => api.get('/telegram/status'),
  setWebhook: () => api.post('/telegram/set-webhook'),
  test: () => api.post('/telegram/test'),
  setGroupLanguage: (language) => api.post('/telegram/group-language', { language }),
  setPromoSettings: (enabled, hour, days) => api.post('/telegram/promo-settings', { enabled, hour, days }),
  promoNow: () => api.post('/telegram/promo-now'),
  boostJob: (jobId) => api.post(`/telegram/boost/${jobId}`),
};

// BA-Scraper API (Admin)
export const baScraperAPI = {
  getConfig: () => api.get('/admin/ba-scraper/config'),
  updateConfig: (data) => api.put('/admin/ba-scraper/config', data),
  run: () => api.post('/admin/ba-scraper/run'),
  getStats: () => api.get('/admin/ba-scraper/stats'),
  check: () => api.get('/admin/ba-scraper/check'),
  deleteAll: () => api.delete('/admin/ba-scraper/jobs'),
  // Review-Workflow
  getPending: () => api.get('/admin/ba-scraper/pending'),
  approveJob: (id) => api.post(`/admin/ba-scraper/approve/${id}`),
  approveAll: () => api.post('/admin/ba-scraper/approve-all'),
  deletePending: (id) => api.delete(`/admin/ba-scraper/pending/${id}`),
};

// IJP Dokumentenservice (Admin)
export const ijpAPI = {
  // Betriebe
  getBetriebe: () => api.get('/ijp/betriebe'),
  createBetrieb: (data) => api.post('/ijp/betriebe', data),
  updateBetrieb: (id, data) => api.put(`/ijp/betriebe/${id}`, data),
  deleteBetrieb: (id) => api.delete(`/ijp/betriebe/${id}`),
  // Bewerber
  getApplicants: (search = '') => api.get('/ijp/applicants', { params: search ? { search } : {} }),
  // Templates (CRUD)
  getTemplates: () => api.get('/ijp/templates'),
  getTemplate: (docType) => api.get(`/ijp/templates/${docType}`),
  getTemplateVariables: () => api.get('/ijp/template-variables'),
  createTemplate: (data) => api.post('/ijp/templates', data),
  updateTemplate: (docType, data) => api.put(`/ijp/templates/${docType}`, data),
  deleteTemplate: (docType) => api.delete(`/ijp/templates/${docType}`),
  // Dokumente
  generateDocument: (data) =>
    api.post('/ijp/documents/generate', data, { responseType: 'blob' }),
};

// CRM (Admin)
export const crmAPI = {
  getCompanies: (params = {}) => api.get('/ijp/crm/companies', { params }),
  createCompany: (data) => api.post('/ijp/crm/companies', data),
  getCompany: (id) => api.get(`/ijp/crm/companies/${id}`),
  updateCompany: (id, data) => api.put(`/ijp/crm/companies/${id}`, data),
  deleteCompany: (id) => api.delete(`/ijp/crm/companies/${id}`),
  createContact: (companyId, data) => api.post(`/ijp/crm/companies/${companyId}/contacts`, data),
  updateContact: (contactId, data) => api.put(`/ijp/crm/contacts/${contactId}`, data),
  deleteContact: (contactId) => api.delete(`/ijp/crm/contacts/${contactId}`),
  getMeta: () => api.get('/ijp/crm/meta'),
  // Pipeline / Deals (Vertrieb)
  getPipeline: () => api.get('/ijp/crm/pipeline'),
  getStats: () => api.get('/ijp/crm/stats'),
  createDeal: (data) => api.post('/ijp/crm/deals', data),
  updateDeal: (id, data) => api.put(`/ijp/crm/deals/${id}`, data),
  deleteDeal: (id) => api.delete(`/ijp/crm/deals/${id}`),
  // Aktivitäten / Timeline / Aufgaben (Phase 2)
  getActivities: (companyId) => api.get(`/ijp/crm/companies/${companyId}/activities`),
  createActivity: (companyId, data) => api.post(`/ijp/crm/companies/${companyId}/activities`, data),
  updateActivity: (id, data) => api.put(`/ijp/crm/activities/${id}`, data),
  deleteActivity: (id) => api.delete(`/ijp/crm/activities/${id}`),
  getOpenTasks: () => api.get('/ijp/crm/tasks'),
  getDocuments: (companyId) => api.get(`/ijp/crm/companies/${companyId}/documents`),
  uploadDocument: (companyId, formData) => api.post(`/ijp/crm/companies/${companyId}/documents`, formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  downloadDocument: (companyId, docId) => api.get(`/ijp/crm/companies/${companyId}/documents/${docId}/download`, { responseType: 'blob' }),
  deleteDocument: (companyId, docId) => api.delete(`/ijp/crm/companies/${companyId}/documents/${docId}`),
  getAllEmployerDocs: () => api.get('/ijp/employer-docs'),
  fillEmployerDoc: (docId, applicantId, signDate, signPlace) => api.post(`/ijp/employer-docs/${docId}/fill`, null, { params: { applicant_id: applicantId, ...(signDate ? { sign_date: signDate } : {}), ...(signPlace ? { sign_place: signPlace } : {}) }, responseType: 'blob' }),
};

// Admin: Betrieb-Portal-Zugang (passwortgeschützter Link) verwalten
export const betriebAccessAPI = {
  get: (betriebId) => api.get(`/ijp/betriebe/${betriebId}/access`),
  createOrReset: (betriebId, data) => api.post(`/ijp/betriebe/${betriebId}/access`, data),
  update: (betriebId, data) => api.patch(`/ijp/betriebe/${betriebId}/access`, data),
  remove: (betriebId) => api.delete(`/ijp/betriebe/${betriebId}/access`),
  getStudents: (betriebId) => api.get(`/ijp/betriebe/${betriebId}/students`),
  // Manuell ein gesammeltes Status-Update an die hinterlegte Betrieb-E-Mail senden
  sendStatusUpdate: (betriebId) => api.post(`/ijp/betriebe/${betriebId}/access/send-status-update`),
  setDocShare: (documentId, shared) =>
    api.patch(`/ijp/documents/${documentId}/share`, { shared_with_betrieb: shared }),
  // Bestehendes Dokument nachträglich „an den Partner" freigeben / sperren
  setPartnerShare: (documentId, shared) =>
    api.patch(`/ijp/documents/${documentId}/share`, { shared_with_partner: shared }),
};

// Öffentliches Betrieb-Portal (Token + Passwort). WICHTIG: eigener Betrieb-Token,
// NICHT der User-Token aus dem axios-Interceptor -> daher direktes fetch.
const _PORTAL_BASE = process.env.NEXT_PUBLIC_API_URL || 'https://ijp-portal.onrender.com/api/v1';
export const betriebPortalAPI = {
  info: async (token) => {
    const r = await fetch(`${_PORTAL_BASE}/betrieb-portal/${token}/info`);
    if (!r.ok) throw new Error('not_found');
    return r.json();
  },
  login: async (token, password) => {
    const r = await fetch(`${_PORTAL_BASE}/betrieb-portal/${token}/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password }),
    });
    if (!r.ok) {
      const body = await r.json().catch(() => ({}));
      throw new Error(body.detail || 'login_failed');
    }
    return r.json();
  },
  me: async (betriebToken) => {
    const r = await fetch(`${_PORTAL_BASE}/betrieb-portal/me`, {
      headers: { Authorization: `Bearer ${betriebToken}` },
    });
    if (!r.ok) throw new Error('unauthorized');
    return r.json();
  },
  downloadDocument: (id, betriebToken) =>
    fetch(`${_PORTAL_BASE}/betrieb-portal/documents/${id}`, {
      headers: { Authorization: `Bearer ${betriebToken}` },
    }),
  downloadStudentZip: (requestId, betriebToken) =>
    fetch(`${_PORTAL_BASE}/betrieb-portal/students/${requestId}/documents.zip`, {
      headers: { Authorization: `Bearer ${betriebToken}` },
    }),
  // Betrieb lädt pro Student eine Unterlage hoch (Arbeitsvertrag/Wohnungsbestätigung, nur PDF).
  uploadDocument: (requestId, documentType, file, betriebToken) => {
    const fd = new FormData();
    fd.append('document_type', documentType);
    fd.append('file', file);
    return fetch(`${_PORTAL_BASE}/betrieb-portal/students/${requestId}/documents`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${betriebToken}` },
      body: fd,
    });
  },
  // Betrieb löscht eine selbst hochgeladene Unterlage wieder.
  deleteDocument: (requestId, documentId, betriebToken) =>
    fetch(`${_PORTAL_BASE}/betrieb-portal/students/${requestId}/documents/${documentId}`, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${betriebToken}` },
    }),
};

// Auth API Erweiterung für Einladungs-Token-Prüfung
export const verifyInviteToken = (token) => api.get(`/auth/verify-invite/${token}`);

// Admin: Partner-Links verwalten
// Admin: Datensicherheit (2FA-Status, Dokument-Zugriffe, Löschfristen)
export const adminSecurityAPI = {
  overview: () => api.get('/admin/security/overview'),
  setPassportRetention: (enabled, months) => api.put('/admin/security/passport-retention', { enabled, ...(months ? { months } : {}) }),
  runPassportRetention: () => api.post('/admin/security/passport-retention/run'),
};

export const adminPartnerLinksAPI = {
  list: () => api.get('/admin/partner-links'),
  create: (data) => api.post('/admin/partner-links', data),
  update: (id, data) => api.patch(`/admin/partner-links/${id}`, data),
  delete: (id) => api.delete(`/admin/partner-links/${id}`),
  importTemplates: () => api.get('/admin/import-templates'),
};

// Admin: Bewerbungsgespräch-Kandidaten (reine IJP-Thematik)
export const adminInterviewCandidatesAPI = {
  list: (partnerSource) => api.get('/admin/interview-candidates', { params: partnerSource ? { partner_source: partnerSource } : {} }),
  create: (data) => api.post('/admin/interview-candidates', data),
  update: (id, data) => api.patch(`/admin/interview-candidates/${id}`, data),
  delete: (id) => api.delete(`/admin/interview-candidates/${id}`),
  uploadCv: (id, formData) => api.post(`/admin/interview-candidates/${id}/cv`, formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  downloadCv: (id) => api.get(`/admin/interview-candidates/${id}/cv`, { responseType: 'blob' }),
  deleteCv: (id) => api.delete(`/admin/interview-candidates/${id}/cv`),
  listPartnerStudents: (partnerSource) => api.get('/admin/interview-candidates/partner-students', { params: { partner_source: partnerSource } }),
};

// Verträge (IJP-Auftrag)
export const contractsAPI = {
  // Admin
  listTemplates: () => api.get('/contracts/templates'),
  uploadTemplate: (formData) => api.post('/contracts/templates', formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  deleteTemplate: (id) => api.delete(`/contracts/templates/${id}`),
  getForRequest: (requestId) => api.get(`/contracts/job-requests/${requestId}`),
  send: (requestId, templateId) => api.post(`/contracts/job-requests/${requestId}`, { template_id: templateId }),
  downloadGenerated: (id) => api.get(`/contracts/${id}/download/generated`, { responseType: 'blob' }),
  downloadSigned: (id) => api.get(`/contracts/${id}/download/signed`, { responseType: 'blob' }),
  // Bewerber
  my: () => api.get('/contracts/my'),
  download: (id) => api.get(`/contracts/${id}/download`, { responseType: 'blob' }),
  sign: (id, formData) => api.post(`/contracts/${id}/sign`, formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
};

// Dokumentenservice: befüllbare Word-Vorlagen (Verträge)
export const documentServiceAPI = {
  listTemplates: () => api.get('/document-service/templates'),
  searchApplicants: (q) => api.get('/document-service/applicants', { params: { q } }),
  searchCompanies: (q) => api.get('/document-service/companies', { params: { q } }),
  generate: (templateId, body) => api.post(`/document-service/templates/${templateId}/generate`, body, { responseType: 'blob' }),
};

// KI-Assistent (Admin) – Antworten mit Werkzeugaufrufen können dauern
export const aiAssistantAPI = {
  chat: (message, conversationId, model = 'sonnet') =>
    api.post('/admin/assistant/chat', { message, conversation_id: conversationId || null, model }, { timeout: 300000 }),
  getCosts: (conversationId) => api.get('/admin/assistant/costs', { params: conversationId ? { conversation_id: conversationId } : {} }),
  listConversations: () => api.get('/admin/assistant/conversations'),
  getConversation: (id) => api.get(`/admin/assistant/conversations/${id}`),
  confirmAction: (id) => api.post(`/admin/assistant/actions/${id}/confirm`, null, { timeout: 300000 }),
  cancelAction: (id) => api.post(`/admin/assistant/actions/${id}/cancel`),
  getAudit: (limit = 300) => api.get('/admin/assistant/audit', { params: { limit } }),
  getCredit: () => api.get('/admin/assistant/credit', { timeout: 60000 }),
  getCompanyAI: () => api.get('/admin/assistant/company-ai'),
  setCompanyAI: (mode) => api.put('/admin/assistant/company-ai', { mode }),
  setCompanyAIPilots: (companyIds) => api.put('/admin/assistant/company-ai/pilots', { company_ids: companyIds }),
  getCompanyUsage: () => api.get('/admin/assistant/company-usage'),
  addTopUp: (amountUsd, toppedUpOn, note) =>
    api.post('/admin/assistant/credit/topups', { amount_usd: amountUsd, topped_up_on: toppedUpOn, note: note || null }),
  removeTopUp: (id) => api.delete(`/admin/assistant/credit/topups/${id}`),
};

// Firmen-KI-Assistent (Premium, nur eigene Firmendaten)
export const companyAssistantAPI = {
  chat: (message, conversationId) =>
    api.post('/company/assistant/chat', { message, conversation_id: conversationId || null }, { timeout: 180000 }),
  getQuota: () => api.get('/company/assistant/quota'),
  listConversations: () => api.get('/company/assistant/conversations'),
  getConversation: (id) => api.get(`/company/assistant/conversations/${id}`),
  confirmAction: (id, publish) => api.post(`/company/assistant/actions/${id}/confirm`, { publish: !!publish }, { timeout: 60000 }),
  cancelAction: (id) => api.post(`/company/assistant/actions/${id}/cancel`),
  markIntroSeen: () => api.post('/company/assistant/intro-seen'),
  setWidgetHidden: (hidden) => api.post('/company/assistant/widget', { hidden: !!hidden }),
};

// Public: Partner-Ansicht (kein Auth, nur Token)
// Partner-Session-Token (nach /login bei passwortgeschütztem Link), pro Link-Token isoliert.
const partnerBase = () => process.env.NEXT_PUBLIC_API_URL || 'https://ijp-portal.onrender.com/api/v1';
const partnerHeaders = (token) => {
  try {
    const pt = typeof window !== 'undefined' ? window.sessionStorage.getItem(`partner_token_${token}`) : null;
    return pt ? { 'X-Partner-Token': pt } : {};
  } catch { return {}; }
};

export const partnerAPI = {
  getMeta: (token) => axios.get(`${partnerBase()}/partner/${token}/meta`),
  login: (token, password) => axios.post(`${partnerBase()}/partner/${token}/login`, { password }),
  getView: (token, params = {}) =>
    axios.get(`${partnerBase()}/partner/${token}`, { params, headers: partnerHeaders(token) }),
  addApplicant: (token, data) =>
    axios.post(`${partnerBase()}/partner/${token}/applicants`, data, { headers: partnerHeaders(token) }),
  getApplicantAccess: (token, applicantId) =>
    axios.post(`${partnerBase()}/partner/${token}/applicants/${applicantId}/access`, {}, { headers: partnerHeaders(token) }),
  // Partner meldet Status (Botschaftstermin/Visum/Reise)
  getSettableStatuses: (token) =>
    axios.get(`${partnerBase()}/partner/${token}/settable-statuses`, { headers: partnerHeaders(token) }),
  setApplicantStatus: (token, applicantId, status, travelDate) =>
    axios.post(`${partnerBase()}/partner/${token}/applicants/${applicantId}/status`, { status, travel_date: travelDate || null }, { headers: partnerHeaders(token) }),
  // Wunsch-Arbeitgeber (nur aus der vom Admin freigegebenen Liste); betriebId null = entfernen
  setEmployerWish: (token, applicantId, betriebId) =>
    axios.post(`${partnerBase()}/partner/${token}/applicants/${applicantId}/employer-wish`, { betrieb_id: betriebId }, { headers: partnerHeaders(token) }),
  // Bewerbungsgespräch-Kandidaten (nur wenn der Link dafür freigeschaltet ist)
  listInterviewCandidates: (token) =>
    axios.get(`${partnerBase()}/partner/${token}/interview-candidates`, { headers: partnerHeaders(token) }),
  createInterviewCandidate: (token, data) =>
    axios.post(`${partnerBase()}/partner/${token}/interview-candidates`, data, { headers: partnerHeaders(token) }),
  updateInterviewCandidate: (token, id, data) =>
    axios.patch(`${partnerBase()}/partner/${token}/interview-candidates/${id}`, data, { headers: partnerHeaders(token) }),
  deleteInterviewCandidate: (token, id) =>
    axios.delete(`${partnerBase()}/partner/${token}/interview-candidates/${id}`, { headers: partnerHeaders(token) }),
  uploadInterviewCandidateCv: (token, id, formData) =>
    axios.post(`${partnerBase()}/partner/${token}/interview-candidates/${id}/cv`, formData, { headers: { ...partnerHeaders(token), 'Content-Type': 'multipart/form-data' } }),
  downloadInterviewCandidateCv: (token, id) =>
    axios.get(`${partnerBase()}/partner/${token}/interview-candidates/${id}/cv`, { responseType: 'blob', headers: partnerHeaders(token) }),
  deleteInterviewCandidateCv: (token, id) =>
    axios.delete(`${partnerBase()}/partner/${token}/interview-candidates/${id}/cv`, { headers: partnerHeaders(token) }),
  // Von IJP „an den Partner" bereitgestellte Unterlagen eines Studenten herunterladen
  downloadSharedDocument: (token, documentId) =>
    axios.get(`${partnerBase()}/partner/${token}/documents/${documentId}`, { responseType: 'blob', headers: partnerHeaders(token) }),
  // ZIP-Export aller von IJP bereitgestellten Unterlagen dieses Partners
  exportDocuments: (token) =>
    axios.get(`${partnerBase()}/partner/${token}/documents.zip`, { responseType: 'blob', headers: partnerHeaders(token) }),
  // Excel-Import: leere Vorlage herunterladen
  downloadImportTemplate: (token) =>
    axios.get(`${partnerBase()}/partner/${token}/import/template`, { responseType: 'blob', headers: partnerHeaders(token) }),
  // Excel-Import: Vorschau (legt nichts an)
  importPreview: (token, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return axios.post(`${partnerBase()}/partner/${token}/import/preview`, fd, {
      headers: { ...partnerHeaders(token), 'Content-Type': 'multipart/form-data' },
    });
  },
  // Excel-Import: Studenten tatsächlich anlegen
  importCommit: (token, file, sendEmail = false) => {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('send_email', sendEmail ? 'true' : 'false');
    return axios.post(`${partnerBase()}/partner/${token}/import/commit`, fd, {
      headers: { ...partnerHeaders(token), 'Content-Type': 'multipart/form-data' },
    });
  },
  // Dokument-Import (ZIP): Vorschau – speichert nichts
  docImportPreview: (token, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return axios.post(`${partnerBase()}/partner/${token}/documents/import/preview`, fd, {
      headers: { ...partnerHeaders(token), 'Content-Type': 'multipart/form-data' },
    });
  },
  // Dokument-Import (ZIP): Dokumente tatsächlich speichern
  docImportCommit: (token, file) => {
    const fd = new FormData();
    fd.append('file', file);
    return axios.post(`${partnerBase()}/partner/${token}/documents/import/commit`, fd, {
      headers: { ...partnerHeaders(token), 'Content-Type': 'multipart/form-data' },
    });
  },
};

export default api;
