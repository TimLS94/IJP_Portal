"use client";

import { createContext, useContext, useState, useEffect } from 'react';
import { authAPI } from '../lib/api';
import i18n from '../i18n';
import { trackLogin, trackOAuthLogin, trackRegister, trackLogout, identifyUser, clearUser } from '../lib/analytics';

const AuthContext = createContext(null);

// Safari wirft bei blockiertem Speicher (ITP / Private Mode / nach Cross-Tab-OAuth)
// einen SecurityError bei localStorage-Zugriff. Immer defensiv kapseln, sonst
// stürzt die App ab (weiße Seite, v.a. nach Google-Login auf Safari).
// "Auf-Behalf"-Session (z.B. Partner füllt Studenten-Profil aus) läuft isoliert im
// sessionStorage – nur für DIESEN Tab, ohne die normale Login-Session (localStorage)
// zu überschreiben. Hat der Tab einen sessionStorage-Token, gilt dieser Speicher.
const authStore = () => {
  try {
    if (typeof window !== 'undefined' && window.sessionStorage.getItem('token')) return window.sessionStorage;
  } catch { /* ignore */ }
  try { if (typeof window !== 'undefined') return window.localStorage; } catch { /* ignore */ }
  return null;
};
const safeGet = (k) => {
  try { const s = authStore(); return s ? s.getItem(k) : null; } catch { return null; }
};
const safeSet = (k, v) => {
  try { const s = authStore(); if (s) s.setItem(k, v); } catch { /* ignore */ }
};
const safeRemove = (k) => {
  try { const s = authStore(); if (s) s.removeItem(k); } catch { /* ignore */ }
};

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // "Auf-Behalf"-Zugang (Partner öffnet Studenten-Profil): Token/User aus der URL
    // in den sessionStorage übernehmen (isoliert pro Tab), dann die URL bereinigen –
    // die normale Login-Session im localStorage bleibt unberührt.
    try {
      if (typeof window !== 'undefined') {
        const sp = new URLSearchParams(window.location.search);
        const ob = sp.get('onbehalf');
        if (ob) {
          window.sessionStorage.setItem('token', ob);
          const u = sp.get('u');
          if (u) {
            try { window.sessionStorage.setItem('user', decodeURIComponent(escape(atob(u)))); } catch { /* ignore */ }
          }
          sp.delete('onbehalf'); sp.delete('u');
          const clean = window.location.pathname + (sp.toString() ? `?${sp.toString()}` : '');
          window.history.replaceState({}, '', clean);
        }
      }
    } catch { /* ignore */ }

    // Beim Start prüfen ob Token vorhanden (Safari-sicher)
    try {
      const token = safeGet('token');
      const savedUser = safeGet('user');
      if (token && savedUser) {
        const parsed = JSON.parse(savedUser);
        setUser(parsed);
        try { identifyUser(parsed.id, parsed.role); } catch {}
      }
    } catch {
      // Defekter/blockierter Speicher -> als nicht eingeloggt behandeln, nicht abstürzen
    }
    setLoading(false);
  }, []);

  // Bevorzugte Sprache des Nutzers als UI-Sprache anwenden (sobald bekannt).
  useEffect(() => {
    const lng = user?.preferred_language;
    if (lng) { try { i18n.changeLanguage(lng); } catch { /* ignore */ } }
  }, [user?.preferred_language]);

  const login = async (email, password) => {
    const response = await authAPI.login(email, password);
    // Admins: zweiter Faktor nötig -> noch keine Sitzung, Login-Seite zeigt den 2FA-Schritt
    if (response.data?.mfa_required) {
      return { mfa: response.data };
    }
    const { access_token, user } = response.data;

    safeSet('token', access_token);
    safeSet('user', JSON.stringify(user));
    setUser(user);
    try { identifyUser(user.id, user.role); trackLogin(user.role); } catch {}

    return user;
  };

  const registerApplicant = async (email, password, firstName, lastName, sourceToken = null, portal = null) => {
    const response = await authAPI.registerApplicant(
      { email, password, role: 'applicant' },
      firstName,
      lastName,
      sourceToken,
      portal
    );
    const { access_token, user } = response.data;

    safeSet('token', access_token);
    safeSet('user', JSON.stringify(user));
    setUser(user);
    try { identifyUser(user.id, user.role); trackRegister('applicant'); } catch {}

    return user;
  };

  const registerCompany = async (email, password, companyName) => {
    const response = await authAPI.registerCompany(
      { email, password, role: 'company' },
      companyName
    );
    const { access_token, user } = response.data;

    safeSet('token', access_token);
    safeSet('user', JSON.stringify(user));
    setUser(user);
    try { identifyUser(user.id, user.role); trackRegister('company'); } catch {}

    return user;
  };

  const logout = () => {
    try { trackLogout(); clearUser(); } catch {}
    safeRemove('token');
    safeRemove('user');
    setUser(null);
  };

  // Abschluss des Admin-Logins nach bestandener 2FA
  const finishLogin = (token, userData) => {
    safeSet('token', token);
    safeSet('user', JSON.stringify(userData));
    setUser(userData);
    try { identifyUser(userData.id, userData.role); trackLogin(userData.role); } catch {}
    return userData;
  };

  // Direkter Login mit Token und User (für OAuth)
  const setAuth = (token, userData) => {
    safeSet('token', token);
    safeSet('user', JSON.stringify(userData));
    setUser(userData);
    try { identifyUser(userData.id, userData.role); trackOAuthLogin(userData.role); } catch {}
  };

  // Bevorzugte Sprache setzen (persistiert serverseitig + lokal + wechselt UI)
  const setLanguage = async (language) => {
    await authAPI.updateLanguage(language);
    setUser((prev) => {
      const next = prev ? { ...prev, preferred_language: language } : prev;
      if (next) safeSet('user', JSON.stringify(next));
      return next;
    });
    try { i18n.changeLanguage(language); } catch { /* ignore */ }
  };

  // Einzelne Felder des Users lokal mergen + persistieren (z.B. has_password nach Setzen).
  const updateUser = (patch) => {
    setUser((prev) => {
      const next = prev ? { ...prev, ...patch } : prev;
      if (next) { try { safeSet('user', JSON.stringify(next)); } catch { /* ignore */ } }
      return next;
    });
  };

  const value = {
    user,
    loading,
    login,
    finishLogin,
    setAuth,
    registerApplicant,
    registerCompany,
    setLanguage,
    updateUser,
    logout,
    isAuthenticated: !!user,
    isApplicant: user?.role === 'applicant',
    isCompany: user?.role === 'company',
    isAdmin: user?.role === 'admin',
  };

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth muss innerhalb eines AuthProviders verwendet werden');
  }
  return context;
}
