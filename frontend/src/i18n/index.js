import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

import de from './locales/de.json';
import ru from './locales/ru.json';
import en from './locales/en.json';
import es from './locales/es.json';

const resources = {
  de: { translation: de },
  ru: { translation: ru },
  en: { translation: en },
  es: { translation: es }
};

// Safari wirft bei blockiertem Speicher (ITP / Private Mode) einen SecurityError
// bei localStorage-Zugriff. Der i18next-Sprachdetektor darf die App dann NICHT
// abstürzen lassen -> vorher prüfen, ob localStorage wirklich nutzbar ist.
function hasLocalStorage() {
  try {
    const k = '__i18n_ls_test__';
    window.localStorage.setItem(k, '1');
    window.localStorage.removeItem(k);
    return true;
  } catch {
    return false;
  }
}

if (!i18n.isInitialized) {
  const setup = i18n.use(initReactI18next);

  const inBrowser = typeof window !== 'undefined';
  const canUseLocalStorage = inBrowser && hasLocalStorage();

  // Language detection only works in the browser
  if (inBrowser) {
    // Bewusst require: Detektor nur im Browser laden (kein window auf dem Server)
    // eslint-disable-next-line @typescript-eslint/no-require-imports
    const LanguageDetector = require('i18next-browser-languagedetector').default;
    setup.use(LanguageDetector);
  }

  setup.init({
    resources,
    fallbackLng: 'de',
    lng: 'de',
    interpolation: {
      escapeValue: false
    },
    ...(inBrowser && {
      // 'querystring' zuerst: Deep-Links wie /arbeitnehmer/krankenkasse?lang=es
      // erzwingen die Sprache zuverlaessig (z.B. aus einem spanischen Blogartikel),
      // unabhaengig von der zuvor gespeicherten Sprache. Param-Name: ?lang=
      detection: canUseLocalStorage
        ? { order: ['querystring', 'localStorage', 'navigator'], caches: ['localStorage'], lookupQuerystring: 'lang' }
        : { order: ['querystring', 'navigator'], caches: [], lookupQuerystring: 'lang' } // Speicher blockiert -> localStorage meiden
    })
  });

  // <html lang> an die gewählte Sprache anpassen: sonst bietet Chrome bei
  // englischer Oberfläche „Seite übersetzen" an, und die Browser-Übersetzung
  // verändert das DOM hinter React (-> insertBefore/removeChild-Abstürze).
  if (inBrowser) {
    const syncHtmlLang = (lng) => {
      try { if (lng) document.documentElement.lang = String(lng).split('-')[0]; } catch { /* ignore */ }
    };
    i18n.on('languageChanged', syncHtmlLang);
    syncHtmlLang(i18n.language);
  }
}

export default i18n;
