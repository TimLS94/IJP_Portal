# Löschkonzept JobOn / IJP

**Verantwortlicher:** IJP International Job Placement UG (haftungsbeschränkt), Berlin
**Plattform:** JobOn (www.jobonportal.de) inkl. IJP-Studentenportal, Partner- und Betrieb-Portal
**Stand:** 22.12.2026 · **Version:** 1.0 · **Nächste Überprüfung:** spätestens 12/2027

> Dieses Dokument legt fest, welche personenbezogenen Daten wie lange gespeichert und wann und wie sie gelöscht werden (Art. 5 Abs. 1 lit. e und Art. 17 DSGVO). Es dient als Nachweis der Rechenschaftspflicht (Art. 5 Abs. 2 DSGVO) und gehört zum Verzeichnis der Verarbeitungstätigkeiten.
>
> **Hinweis:** Die gesetzlichen Aufbewahrungsfristen (Abschnitt 3) sind vor der Freigabe von Steuerberatung bzw. Rechtsberatung zu bestätigen. Fristen mit dem Status „geplant“ sind Festlegungen dieses Konzepts, die technisch noch nicht automatisch umgesetzt sind und bis dahin manuell eingehalten werden müssen.

---

## 1. Grundsätze

1. **Datenminimierung:** Daten werden nur so lange gespeichert, wie es für den Zweck nötig ist oder eine gesetzliche Pflicht besteht.
2. **Startereignis:** Jede Frist beginnt mit einem festgelegten Ereignis (z. B. Hochladen, Ende der Vermittlung, letzte Anmeldung).
3. **Löschen statt Sperren:** Nach Fristablauf werden Daten gelöscht. Nur wenn eine gesetzliche Aufbewahrungspflicht entgegensteht, werden sie gesperrt (nur noch für diesen Zweck zugänglich) und nach Ablauf der Pflicht gelöscht.
4. **Vollständig löschen:** Gelöscht werden Datenbankeintrag **und** Datei im Speicher (Cloudflare R2) sowie Verknüpfungen (z. B. mit Bewerbungen geteilte Dokumente).
5. **Nachweis:** Automatische Löschläufe werden protokolliert (Anzahl, Zeitpunkt, Auslöser) und per Telegram an IJP gemeldet. Es werden dabei keine Namen protokolliert.

## 2. Verantwortlichkeiten

| Rolle | Aufgabe |
|---|---|
| Geschäftsführung IJP | Freigabe dieses Konzepts, jährliche Überprüfung |
| Admin (Plattformbetrieb) | Löschfristen im Admin-Bereich aktiv halten (Admin → Einstellungen → Datensicherheit), Löschanfragen bearbeiten, manuelle Löschungen nach Abschnitt 3 |
| Technik | Umsetzung automatischer Löschungen, Kontrolle der Löschläufe |

Löschanfragen von Betroffenen (Art. 17 DSGVO) werden **innerhalb eines Monats** bearbeitet (Art. 12 Abs. 3 DSGVO).

## 3. Datenkategorien und Löschfristen

Status: **automatisch** = technisch umgesetzt · **manuell** = Löschung durch Admin · **geplant** = noch umzusetzen, bis dahin manuell

### 3.1 Bewerber / Studenten

| Datenkategorie | Speicherort | Zweck | Frist (Startereignis) | Status |
|---|---|---|---|---|
| **Reisepass-Kopien** | Dokumente (R2) | Vermittlung, Visum, Arbeitgeber | **12 Monate nach dem Hochladen** | **automatisch** (täglicher Lauf; im Admin-Bereich eingeschaltet) |
| Visum / Arbeitsgenehmigung | Dokumente (R2) | Vermittlung, Nachweis gegenüber Arbeitgeber | 12 Monate nach dem Hochladen | geplant |
| Lebenslauf, Zeugnisse, Sprachzertifikate, Immatrikulation, Foto, sonstige Unterlagen | Dokumente (R2) | Bewerbung, Vermittlung | Solange das Konto besteht; bei Kontolöschung sofort | automatisch (Kontolöschung) |
| Profildaten (Name, Kontakt, Geburtsdatum, Adresse, Sprachkenntnisse usw.) | Datenbank | Bewerbung, Vermittlung | Solange das Konto besteht; inaktive Konten: siehe 3.6 | automatisch (Kontolöschung) / geplant (Inaktivität) |
| IJP-Aufträge (Status, Betrieb, Reisedatum, Notizen) | Datenbank | Durchführung der Vermittlung | 3 Jahre nach Abschluss der Vermittlung (Verjährung, § 195 BGB) | geplant |
| Bewerbungen bei Firmen über JobOn | Datenbank | Bewerbungsverfahren | 6 Monate nach Absage bzw. Abschluss (AGG-Fristen: § 15 Abs. 4 AGG, § 61b ArbGG) | geplant |
| Vermittlungsverträge (unterschrieben) | Datenbank / R2 | Vertrag, Abrechnung | 6 Jahre nach Vertragsende (Handelsbrief, § 257 HGB); sind sie Buchungsbeleg: 8 Jahre (§ 147 AO, § 257 HGB) | manuell |
| Gesprächs-Kandidaten (inkl. CV) | Datenbank | Vorauswahl für Bewerbungsgespräche | 6 Monate nach dem Gesprächstermin bzw. Anlage | geplant |
| Wunsch-Arbeitgeber (Partner-Angabe) | Datenbank | Vermittlung | mit dem Bewerberkonto | automatisch (Kontolöschung) |
| Krankenkassen-Anmeldungen (BARMER-Formular) | Datenbank | Weitergabe an die Krankenkasse | 12 Monate nach Eingang | geplant |

### 3.2 Firmen / Arbeitgeber

| Datenkategorie | Speicherort | Zweck | Frist (Startereignis) | Status |
|---|---|---|---|---|
| Firmenkonto, Ansprechpartner | Datenbank | Nutzung der Plattform | Solange das Konto besteht; inaktive Konten: siehe 3.6 | automatisch (Kontolöschung) / geplant |
| Stellenanzeigen | Datenbank | Veröffentlichung | Nach Ablauf archiviert; **90 Tage nach Archivierung gelöscht** | **automatisch** (einstellbar) |
| Rechnungen / Zahlungen (Stripe) | Stripe, Buchhaltung | Abrechnung | 8 Jahre (Buchungsbelege, § 147 AO, § 257 HGB) | manuell (Buchhaltung) |
| KI-Assistent für Firmen (Chatverläufe, Protokoll) | Datenbank | Funktion, Nachvollziehbarkeit | 12 Monate nach letzter Nachricht | geplant |

### 3.3 Partner und Betriebe (B2B)

| Datenkategorie | Speicherort | Zweck | Frist (Startereignis) | Status |
|---|---|---|---|---|
| Partner-Links, Betrieb-Portal-Zugänge | Datenbank | Zusammenarbeit | Bis zum Ende der Zusammenarbeit; danach deaktivieren und nach 12 Monaten löschen | manuell |
| CRM-Kontakte, Deals, Aktivitäten | Datenbank | Geschäftsbeziehung | 3 Jahre nach dem letzten Kontakt; sofort auf Widerspruch | manuell |

### 3.4 Kommunikation

| Datenkategorie | Speicherort | Zweck | Frist (Startereignis) | Status |
|---|---|---|---|---|
| E-Mail-Versandprotokoll | Datenbank | Nachweis, Fehleranalyse | 12 Monate nach Versand | geplant |
| Abmeldeliste (E-Mail-Sperrliste) | Datenbank | Abmeldung respektieren | Solange die Abmeldung gilt (sonst würde wieder gemailt) | bewusst dauerhaft |
| In-App-Benachrichtigungen | Datenbank | Information der Nutzer | 12 Monate nach Erstellung | geplant |
| Telegram-Abonnements | Datenbank | Stellen-Benachrichtigung | Bis zur Abmeldung | automatisch (Abmeldung) |
| Kontaktformular / Anfragen | Datenbank, E-Mail | Bearbeitung | 12 Monate nach Abschluss; Geschäftsbriefe 6 Jahre (§ 257 HGB) | manuell |

### 3.5 Sicherheit und Betrieb

| Datenkategorie | Speicherort | Zweck | Frist (Startereignis) | Status |
|---|---|---|---|---|
| **Dokument-Zugriffsprotokoll** (wer hat wann welche Bewerber-Dokumente geladen) | Datenbank | Erkennung von Datenabfluss, Nachweis bei Vorfällen | **12 Monate nach dem Zugriff** | **automatisch** |
| Zwei-Faktor-Daten der Admins (verschlüsseltes Geheimnis, Notfall-Codes als Hash) | Datenbank | Zugriffsschutz | Bis zur Entfernung des Admin-Kontos | automatisch (Kontolöschung) |
| Passwort-Reset-Links | Datenbank | Passwort zurücksetzen | Verfallen nach 1 Stunde | automatisch (Verfall) |
| Partner-Zugang „Profil ausfüllen“ | Browser-Sitzung | Profil im Auftrag ausfüllen | Verfällt nach 8 Stunden | automatisch (Verfall) |
| Admin-KI-Assistent (Chatverläufe, Aktionsprotokoll) | Datenbank | Funktion, Nachvollziehbarkeit von Änderungen | 12 Monate nach letzter Nachricht | geplant |
| Server- und Fehlerprotokolle | Render, Vercel | Betrieb, Fehleranalyse | Nach Vorgabe des Anbieters (tarifabhängig, wenige Tage bis Wochen) | beim Anbieter |
| Fehlermeldungen per Telegram | Telegram-Chat | Fehleranalyse (ohne Formular-/Dokumentinhalte) | 12 Monate | manuell |

### 3.6 Inaktive Konten

| Regel | Status |
|---|---|
| Konten ohne Anmeldung seit **24 Monaten** erhalten eine E-Mail-Ankündigung; ohne Anmeldung innerhalb von **30 Tagen** wird das Konto mit allen Dokumenten gelöscht. Ausgenommen: Daten mit gesetzlicher Aufbewahrungspflicht (gesperrt bis Fristende). | geplant |

## 4. Technische Umsetzung

### 4.1 Automatische Löschläufe
- **Täglich 03:00 UTC** (Backend-Hintergrundaufgabe `daily_retention_job`):
  - Reisepass-Kopien älter als 12 Monate (ab Hochladedatum) werden gelöscht, sofern die Löschfrist im Admin-Bereich eingeschaltet ist. Je Lauf höchstens 500 Dokumente.
  - Dokument-Zugriffsprotokoll: Einträge älter als 12 Monate.
- **Alle 6 Stunden:** Abgelaufene Stellen archivieren; archivierte Stellen nach 90 Tagen löschen.
- **Einstellung und Kontrolle:** Admin → Einstellungen → Datensicherheit. Dort stehen Vorschau (Anzahl fälliger Pässe), Ein/Aus, „Jetzt löschen“ und das Ergebnis des letzten Laufs.
- **Meldung:** Jeder Lauf mit Löschungen wird per Telegram gemeldet (nur Anzahlen).
- Code: `backend/app/services/retention_service.py`, `backend/app/main.py` (`daily_retention_job`).

### 4.2 Was beim Löschen passiert
1. Verknüpfungen werden entfernt (z. B. Dokument mit Bewerbungen geteilt).
2. Der Datenbankeintrag wird gelöscht.
3. Erst danach wird die Datei in Cloudflare R2 gelöscht. So bleibt nie ein Eintrag zurück, der auf eine fehlende Datei zeigt.

Eine Wiederherstellung ist danach nicht möglich, außer aus Datenbank-Sicherungen (4.3).

### 4.3 Sicherungen (Backups)
- Datenbank-Sicherungen bei Render werden nach dem Rotationsplan des Tarifs überschrieben. Gelöschte Daten verschwinden aus den Sicherungen spätestens mit deren Ablauf.
- Wird eine Sicherung eingespielt, müssen die Löschläufe danach erneut ausgeführt werden. Sie laufen täglich automatisch; bei Bedarf „Jetzt löschen“ verwenden. So werden zwischenzeitlich gelöschte Daten nicht wiederhergestellt.
- Dateien in Cloudflare R2 werden ohne Versionierung gespeichert und beim Löschen sofort entfernt. **Zu prüfen:** In R2 darf keine Objekt-Versionierung oder Aufbewahrungsregel aktiviert sein.

### 4.4 Löschung auf Anfrage (Art. 17 DSGVO)
- **Selbst:** Nutzer können ihr Konto unter „Konto“ selbst endgültig löschen. Gelöscht werden Profil, Dokumente (inkl. Dateien), Bewerbungen, IJP-Aufträge und Interviews.
- **Per Anfrage** (E-Mail an IJP): Ein Admin löscht innerhalb eines Monats und bestätigt die Löschung schriftlich. Daten mit Aufbewahrungspflicht werden gesperrt statt gelöscht, und der Betroffene wird darüber informiert.
- **Auskunft/Datenexport** (Art. 15/20 DSGVO): Ein Admin erstellt im Admin-Bereich einen Datenexport des Nutzers als JSON und schickt ihn an den Betroffenen.

## 5. Auftragsverarbeiter

Bei Löschung in JobOn werden die Daten in unseren Systemen gelöscht. Bei Dienstleistern gelten deren Fristen laut Auftragsverarbeitungsvertrag (AVV):

| Dienstleister | Daten | Löschung |
|---|---|---|
| Render (Backend, Datenbank) | alle Plattformdaten | mit Löschung in der Datenbank; Sicherungen nach Rotation |
| Vercel (Frontend) | Server-Logs | nach Vorgabe des Anbieters |
| Cloudflare R2 | Dokumente | sofort beim Löschen |
| SendGrid / Gmail | versendete E-Mails, Versandprotokolle | nach Vorgabe des Anbieters |
| Anthropic (KI) | Inhalte von KI-Anfragen | nach Vorgabe des Anbieters laut AVV/Commercial Terms |
| DeepL | zu übersetzende Texte | nach Vorgabe des Anbieters |
| Stripe | Zahlungsdaten | gesetzliche Fristen des Anbieters |
| Telegram | Bot-Nachrichten, Alarme | Chatverlauf manuell bereinigen |

## 6. Überprüfung

- **Jährlich** (spätestens 12/2027) und bei neuen Datenkategorien oder Funktionen: Konzept prüfen, Status „geplant“ abarbeiten.
- **Monatlich:** Im Admin-Bereich unter Datensicherheit prüfen, dass die Löschfrist eingeschaltet ist und der letzte Lauf erfolgreich war.

## 7. Offene Punkte (Umsetzungsplan)

1. Löschfrist für Visum/Arbeitsgenehmigung (12 Monate) automatisieren.
2. Inaktive Konten (24 Monate + 30 Tage Ankündigung) automatisieren.
3. Bewerbungen (6 Monate nach Abschluss), IJP-Aufträge (3 Jahre nach Abschluss) und Gesprächs-Kandidaten (6 Monate) automatisieren.
4. E-Mail-Protokoll, Benachrichtigungen und KI-Chatverläufe (12 Monate) automatisieren.
5. R2-Einstellungen prüfen (keine Versionierung/Aufbewahrungsregeln).
6. Gesetzliche Fristen (Abschnitt 3) mit Steuerberatung und Rechtsberatung bestätigen.
7. Datenschutzerklärung um die Speicherdauer der Pass-Kopien (12 Monate) ergänzen.

## Änderungshistorie

| Datum | Version | Änderung |
|---|---|---|
| 22.12.2026 | 1.0 | Erstfassung; automatische Löschung von Reisepass-Kopien (12 Monate) und des Dokument-Zugriffsprotokolls eingeführt |
