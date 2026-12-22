import { Metadata } from "next";
import { Shield, Mail } from "lucide-react";

export const metadata: Metadata = {
  title: "Datenschutzerklärung",
  description: "Datenschutzerklärung der IJP International Job Placement UG - Informationen zur Datenverarbeitung, Ihren Rechten und Cookies gemäß DSGVO.",
  robots: { index: true, follow: true },
};

export default function DatenschutzPage() {
  return (
    <div className="min-h-screen bg-gray-50 py-12">
      <div className="container mx-auto px-4">
        <div className="max-w-3xl mx-auto">
          <div className="flex items-center gap-3 mb-8">
            <Shield className="h-10 w-10 text-primary-600" />
            <h1 className="text-4xl font-bold text-gray-900">Datenschutzerklärung</h1>
          </div>
          
          <div className="bg-white rounded-2xl shadow-sm p-8 space-y-8">
            
            {/* Einleitung */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">1. Datenschutz auf einen Blick</h2>
              <div className="text-gray-700 space-y-4">
                <h3 className="font-semibold">Allgemeine Hinweise</h3>
                <p>Die folgenden Hinweise geben einen einfachen Überblick darüber, was mit Ihren personenbezogenen Daten passiert, wenn Sie diese Website besuchen.</p>
              </div>
            </section>

            {/* Verantwortlicher */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">2. Verantwortlicher</h2>
              <div className="text-gray-700 space-y-2">
                <p className="font-semibold">IJP International Job Placement UG (haftungsbeschränkt)</p>
                <p>Husemannstr. 9</p>
                <p>10435 Berlin</p>
                <p className="mt-4 flex items-center gap-2">
                  <Mail className="h-4 w-4" />
                  E-Mail: service@internationaljobplacement.com
                </p>
                <p className="mt-4">Verantwortliche Stelle ist die natürliche oder juristische Person, die allein oder gemeinsam mit anderen über die Zwecke und Mittel der Verarbeitung von personenbezogenen Daten entscheidet.</p>
              </div>
            </section>

            {/* Datenerfassung */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">3. Datenerfassung auf dieser Website</h2>
              <div className="text-gray-700 space-y-4">
                <h3 className="font-semibold mt-6">Wer ist verantwortlich für die Datenerfassung?</h3>
                <p>Die Datenverarbeitung auf dieser Website erfolgt durch den Websitebetreiber. Dessen Kontaktdaten können Sie dem Impressum entnehmen.</p>
                
                <h3 className="font-semibold mt-6">Wie erfassen wir Ihre Daten?</h3>
                <p>Ihre Daten werden zum einen dadurch erhoben, dass Sie uns diese mitteilen. Hierbei kann es sich z.B. um Daten handeln, die Sie in ein Kontaktformular eingeben.</p>
                <p>Andere Daten werden automatisch oder nach Ihrer Einwilligung beim Besuch der Website durch unsere IT-Systeme erfasst.</p>

                <h3 className="font-semibold mt-6">Wofür nutzen wir Ihre Daten?</h3>
                <p>Ein Teil der Daten wird erhoben, um eine fehlerfreie Bereitstellung der Website zu gewährleisten. Andere Daten können zur Analyse Ihres Nutzerverhaltens verwendet werden.</p>
              </div>
            </section>

            {/* Rechte */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">4. Ihre Rechte</h2>
              <div className="text-gray-700 space-y-4">
                <p>Sie haben jederzeit das Recht, unentgeltlich Auskunft über Herkunft, Empfänger und Zweck Ihrer gespeicherten personenbezogenen Daten zu erhalten.</p>
                <ul className="list-disc list-inside space-y-2 ml-4">
                  <li>Recht auf Auskunft (Art. 15 DSGVO)</li>
                  <li>Recht auf Berichtigung (Art. 16 DSGVO)</li>
                  <li>Recht auf Löschung (Art. 17 DSGVO)</li>
                  <li>Recht auf Einschränkung der Verarbeitung (Art. 18 DSGVO)</li>
                  <li>Recht auf Datenübertragbarkeit (Art. 20 DSGVO)</li>
                  <li>Widerspruchsrecht (Art. 21 DSGVO)</li>
                </ul>
              </div>
            </section>

            {/* Registrierung */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">5. Registrierung auf dieser Website</h2>
              <div className="text-gray-700 space-y-4">
                <p>Sie können sich auf dieser Website registrieren, um zusätzliche Funktionen zu nutzen. Die dazu eingegebenen Daten verwenden wir nur zum Zwecke der Nutzung des jeweiligen Angebotes.</p>
                
                <h3 className="font-semibold mt-4">Daten von Bewerbern</h3>
                <ul className="list-disc list-inside space-y-1 ml-4">
                  <li>Name, Kontaktdaten, Geburtsdatum</li>
                  <li>Qualifikationen, Sprachkenntnisse, Berufserfahrung</li>
                  <li>Bewerbungsunterlagen (Lebenslauf, Zeugnisse etc.)</li>
                </ul>

                <h3 className="font-semibold mt-4">Daten von Unternehmen</h3>
                <ul className="list-disc list-inside space-y-1 ml-4">
                  <li>Firmenname, Anschrift, Kontaktdaten</li>
                  <li>Ansprechpartner und deren Kontaktdaten</li>
                  <li>Stellenangebote und Anforderungsprofile</li>
                </ul>
              </div>
            </section>

            {/* Weitergabe */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">6. Weitergabe von Daten</h2>
              <p className="text-gray-700">Eine Übermittlung Ihrer persönlichen Daten an Dritte zu anderen als den im Folgenden aufgeführten Zwecken findet nicht statt. Wir geben Ihre persönlichen Daten nur an Dritte weiter, wenn Sie Ihre ausdrückliche Einwilligung dazu erteilt haben.</p>

              <h3 className="font-semibold mt-6 text-gray-900">Krankenkassen-Anmeldung (Partner BARMER / my-insurance24)</h3>
              <div className="text-gray-700 space-y-4 mt-2">
                <p>Auf unseren Informationsseiten zur Krankenversicherung können Sie als eingeloggte Nutzerin oder eingeloggter Nutzer Ihr Interesse an einer Mitgliedschaft bekunden. Wir sind dabei <strong>kein Versicherungsvermittler und keine Versicherungsberatung und beraten nicht</strong> zu Versicherungen; wir stellen lediglich den Kontakt zu unserem Partner her.</p>
                <p>Wenn Sie auf „Zur Anmeldung&quot; klicken, speichern wir zur Bearbeitung folgende Daten und leiten Sie anschließend zum Antragsformular unseres Partners (my-insurance24, betrieben von der COVAGO GmbH) weiter:</p>
                <ul className="list-disc list-inside space-y-1 ml-4">
                  <li>Name und E-Mail-Adresse</li>
                  <li>Angabe, ob Sie einen Versicherungsnachweis für die Botschaft benötigen</li>
                  <li>gewählte Sprache sowie Zeitpunkt der Anmeldung</li>
                </ul>
                <p>Rechtsgrundlage ist Ihre Einwilligung (Art. 6 Abs. 1 lit. a DSGVO), die Sie beim Absenden erteilen und jederzeit mit Wirkung für die Zukunft widerrufen können. Die Verarbeitung dient dazu, Ihre Anmeldung zu bearbeiten und Sie – sofern gewünscht – beim Nachweis für die Botschaft zu unterstützen.</p>
                <p>Die Daten, die Sie anschließend direkt im Antragsformular unter www.my-insurance24.com eingeben, werden von dem dortigen Anbieter (COVAGO GmbH) als eigenständig Verantwortlichem bzw. von der BARMER verarbeitet. Es gelten insoweit deren Datenschutzbestimmungen.</p>
              </div>
            </section>

            {/* Speicherdauer */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">7. Speicherdauer</h2>
              <div className="text-gray-700 space-y-4">
                <p>Wir speichern Ihre personenbezogenen Daten nur so lange, wie es für die Erfüllung der Zwecke, für die sie erhoben wurden, erforderlich ist oder wie es die gesetzlichen Aufbewahrungsfristen vorsehen. Im Einzelnen gilt:</p>
                <ul className="list-disc list-inside space-y-1 ml-4">
                  <li><strong>Reisepass-Kopien:</strong> Hochgeladene Reisepässe werden 12 Monate nach dem Hochladen automatisch gelöscht. Wird der Pass danach noch benötigt (z. B. für eine laufende Vermittlung), bitten wir Sie, ihn erneut hochzuladen.</li>
                  <li><strong>Nutzerkonto und übrige Unterlagen:</strong> Profil, Lebenslauf und weitere Dokumente speichern wir, solange Ihr Konto besteht. Löschen Sie Ihr Konto, werden Profil, Dokumente, Bewerbungen und Bewerbungsaufträge gelöscht, soweit keine gesetzlichen Aufbewahrungspflichten entgegenstehen.</li>
                  <li><strong>Protokolle von Dokumentabrufen:</strong> Zum Schutz Ihrer Unterlagen vor unbefugtem Zugriff protokollieren wir, wer wann welche Dokumente heruntergeladen hat (Nutzerkennung, Zeitpunkt, IP-Adresse). Diese Protokolle werden nach 12 Monaten automatisch gelöscht. Rechtsgrundlage ist unser berechtigtes Interesse an der Datensicherheit (Art. 6 Abs. 1 lit. f DSGVO, Art. 32 DSGVO).</li>
                  <li><strong>Geschäfts- und Abrechnungsunterlagen:</strong> Rechnungen und steuerlich relevante Unterlagen bewahren wir entsprechend den gesetzlichen Fristen (in der Regel 6 bzw. 8 Jahre nach § 147 AO und § 257 HGB) auf.</li>
                </ul>
              </div>
            </section>

            {/* Cookies */}
            <section id="cookies">
              <h2 className="text-xl font-semibold text-gray-900 mb-4">8. Cookies, lokale Speicherung und Analyse</h2>
              <div className="text-gray-700 space-y-4">
                <p>Für den Betrieb der Website speichern wir technisch notwendige Informationen in Ihrem Browser (z. B. Ihre Anmeldung, Ihre Spracheinstellung und Ihre Entscheidung im Cookie-Banner). Rechtsgrundlage ist § 25 Abs. 2 Nr. 2 TDDDG bzw. Art. 6 Abs. 1 lit. b DSGVO.</p>
                <h3 className="font-semibold mt-6">Google Analytics</h3>
                <p>Nur wenn Sie im Cookie-Banner zustimmen, nutzen wir Google Analytics 4 der Google Ireland Limited, Gordon House, Barrow Street, Dublin 4, Irland. Dabei werden Cookies gesetzt und Nutzungsdaten (z. B. aufgerufene Seiten, Gerät, ungefährer Standort) erhoben. Sind Sie eingeloggt, übermitteln wir zusätzlich eine pseudonyme Nutzerkennung und Ihre Rolle (Bewerber/Arbeitgeber) – keine Namen oder E-Mail-Adressen. Eine Übermittlung in die USA ist möglich; sie erfolgt auf Grundlage des EU-US Data Privacy Framework. Rechtsgrundlage ist Ihre Einwilligung (§ 25 Abs. 1 TDDDG, Art. 6 Abs. 1 lit. a DSGVO). Sie können sie jederzeit widerrufen, indem Sie die Website-Daten Ihres Browsers löschen und im erneut erscheinenden Banner „Ablehnen“ wählen.</p>
                <h3 className="font-semibold mt-6">Spamschutz</h3>
                <p>Auf einzelnen Formularen nutzen wir Cloudflare Turnstile (Cloudflare, Inc., USA), um automatisierte Anfragen abzuwehren. Dabei werden technische Merkmale Ihres Browsers geprüft. Rechtsgrundlage ist unser berechtigtes Interesse am Schutz vor Missbrauch (Art. 6 Abs. 1 lit. f DSGVO).</p>
              </div>
            </section>

            {/* SSL */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">9. SSL-Verschlüsselung</h2>
              <p className="text-gray-700">Diese Seite nutzt aus Sicherheitsgründen und zum Schutz der Übertragung vertraulicher Inhalte eine SSL-Verschlüsselung. Eine verschlüsselte Verbindung erkennen Sie daran, dass die Adresszeile des Browsers von &quot;http://&quot; auf &quot;https://&quot; wechselt.</p>
            </section>

            {/* KI-Dienste */}
            <section id="ki">
              <h2 className="text-xl font-semibold text-gray-900 mb-4">10. Einsatz von KI-Diensten</h2>
              <div className="text-gray-700 space-y-4">
                <h3 className="font-semibold">10.1 Anbieter</h3>
                <p>Für einzelne Funktionen nutzen wir das Sprachmodell „Claude“ des Anbieters Anthropic. Anthropic verarbeitet die Daten als unser Auftragsverarbeiter auf Grundlage eines Vertrags zur Auftragsverarbeitung (Art. 28 DSGVO). Dabei können Daten in die USA übermittelt werden. Die Übermittlung erfolgt auf Grundlage des Angemessenheitsbeschlusses der EU-Kommission zum EU-US Data Privacy Framework (Art. 45 DSGVO) bzw. der EU-Standardvertragsklauseln (Art. 46 Abs. 2 lit. c DSGVO). Nach den Vertragsbedingungen nutzt Anthropic die übermittelten Daten nicht zum Training seiner Modelle und speichert sie nur befristet, soweit dies zur Missbrauchserkennung erforderlich ist.</p>

                <h3 className="font-semibold mt-6">10.2 KI-Assistent für Arbeitgeber (Premium)</h3>
                <p>Arbeitgeber mit Premium-Zugang können ihre eigenen Stellenanzeigen und die bei ihnen eingegangenen Bewerbungen mit einem KI-Assistenten auswerten (z. B. nach Sprachniveau, Verfügbarkeit oder Bewerbungsstatus) und neue Stellenanzeigen entwerfen lassen.</p>
                <ul className="list-disc list-inside space-y-1 ml-4">
                  <li><strong>Verarbeitete Daten:</strong> Name, Stelle, Bewerbungsstatus und -datum, Sprachkenntnisse, Verfügbarkeitszeitraum, Berufserfahrung, Ausbildung/Studium, Match-Wert sowie Notizen des Arbeitgebers zur Bewerbung.</li>
                  <li><strong>Nicht übermittelt werden:</strong> Kontaktdaten (E-Mail, Telefon, Adresse), Geburtsdatum bzw. Alter, Geschlecht und Staatsangehörigkeit.</li>
                  <li><strong>Zugriff:</strong> Der Assistent hat technisch ausschließlich Zugriff auf die Daten des jeweiligen Arbeitgebers.</li>
                  <li><strong>Keine automatisierten Entscheidungen:</strong> Der Assistent trifft keine Auswahl- oder Eignungsentscheidungen und erstellt keine Rangfolgen von Bewerberinnen und Bewerbern; Entscheidungen trifft allein der Arbeitgeber. Eine automatisierte Entscheidung im Sinne von Art. 22 DSGVO findet nicht statt. Änderungen (z. B. das Anlegen einer Stellenanzeige) werden erst nach ausdrücklicher Bestätigung durch den Arbeitgeber ausgeführt.</li>
                  <li><strong>Verantwortlichkeit:</strong> Für die Bewerbungsdaten ist der jeweilige Arbeitgeber verantwortlich, der sie zur Durchführung des Bewerbungsverfahrens verarbeitet (Art. 6 Abs. 1 lit. b DSGVO). Wir handeln insoweit als Auftragsverarbeiter des Arbeitgebers.</li>
                  <li><strong>Speicherung:</strong> Gesprächsverläufe und ein Protokoll der Abfragen werden gespeichert, solange das Arbeitgeberkonto besteht.</li>
                </ul>

                <h3 className="font-semibold mt-6">10.3 Auslesen von Lebensläufen</h3>
                <p>Wenn Sie einen Lebenslauf hochladen und die automatische Übernahme nutzen, wird der Text des Lebenslaufs an einen KI-Dienst übermittelt, der daraus Profilangaben (z. B. Name, Kontaktdaten, Ausbildung, Sprachkenntnisse) vorschlägt. Diese Vorschläge können Sie vor dem Speichern prüfen und ändern. Hierfür nutzen wir ausschließlich Anthropic (Ziffer 10.1). Ist dieser Dienst nicht erreichbar, werden die Angaben ohne externen Dienst direkt auf unseren Servern ausgelesen. Rechtsgrundlage ist Art. 6 Abs. 1 lit. b DSGVO (Bereitstellung der von Ihnen gewünschten Funktion).</p>

                <h3 className="font-semibold mt-6">10.4 Interne Nutzung</h3>
                <p>Unsere Mitarbeiterinnen und Mitarbeiter nutzen KI-Dienste zur Unterstützung interner Abläufe, etwa zum Vorbereiten von Dokumenten und zur Auswertung von Bewerbungsaufträgen. Dabei werden nur die jeweils erforderlichen Daten übermittelt; Entscheidungen treffen stets Menschen. Rechtsgrundlage ist Art. 6 Abs. 1 lit. b bzw. lit. f DSGVO; unser berechtigtes Interesse liegt in einer effizienten Bearbeitung.</p>

                <h3 className="font-semibold mt-6">10.5 Ihre Rechte</h3>
                <p>Ihre Rechte aus Ziffer 4 gelten auch hier. Sie können insbesondere der Verarbeitung auf Grundlage berechtigter Interessen widersprechen (Art. 21 DSGVO).</p>
              </div>
            </section>

            {/* Dienstleister */}
            <section id="dienstleister">
              <h2 className="text-xl font-semibold text-gray-900 mb-4">12. Eingesetzte Dienstleister</h2>
              <div className="text-gray-700 space-y-4">
                <p>Wir setzen folgende Dienstleister als Auftragsverarbeiter (Art. 28 DSGVO) ein. Erfolgt dabei eine Übermittlung in die USA oder andere Drittländer, geschieht dies auf Grundlage des EU-US Data Privacy Framework bzw. von EU-Standardvertragsklauseln.</p>
                <ul className="list-disc list-inside space-y-1 ml-4">
                  <li><strong>Hosting Server und Datenbank:</strong> Render Services, Inc., USA</li>
                  <li><strong>Hosting Website:</strong> Vercel Inc., USA</li>
                  <li><strong>Speicherung hochgeladener Dokumente:</strong> Cloudflare, Inc., USA (Cloudflare R2)</li>
                  <li><strong>E-Mail-Versand:</strong> Twilio Inc. / SendGrid, USA – für System-E-Mails (z. B. Bestätigungen, Benachrichtigungen, Jobalerts)</li>
                  <li><strong>Geschäftliche E-Mail-Kommunikation:</strong> Google Ireland Limited (Gmail)</li>
                  <li><strong>Übersetzung von Stellenanzeigen:</strong> DeepL SE, Köln – es werden nur Stelleninhalte übermittelt</li>
                  <li><strong>KI-Dienste:</strong> Anthropic, siehe Ziffer 10</li>
                </ul>
              </div>
            </section>

            {/* Google-Login */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">13. Anmeldung mit Google</h2>
              <p className="text-gray-700">Wenn Sie sich mit Ihrem Google-Konto anmelden, erhalten wir von der Google Ireland Limited Ihren Namen, Ihre E-Mail-Adresse und eine Google-Kennung. Rechtsgrundlage ist Art. 6 Abs. 1 lit. b DSGVO. Es gelten zusätzlich die Datenschutzbestimmungen von Google.</p>
            </section>

            {/* Zahlungen */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">14. Zahlungen</h2>
              <p className="text-gray-700">Zahlungen für Premium und kostenpflichtige Leistungen werden über Stripe (Stripe Payments Europe, Ltd., Dublin, Irland) abgewickelt. Stripe verarbeitet die Zahlungsdaten als eigenständig Verantwortlicher; wir erhalten keine vollständigen Karten- oder Kontodaten. Rechtsgrundlage ist Art. 6 Abs. 1 lit. b DSGVO.</p>
            </section>

            {/* Telegram */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">15. Telegram-Bot</h2>
              <p className="text-gray-700">Wenn Sie unseren Telegram-Bot abonnieren, speichern wir Ihre Telegram-Chat-ID, Ihren Benutzernamen und Vornamen (soweit in Telegram hinterlegt), Ihre Sprache und Ihre Filtereinstellungen, um Ihnen passende Stellen zu senden. Die Nachrichten laufen über Telegram (Telegram Messenger Inc. bzw. Telegram FZ-LLC, Vereinigte Arabische Emirate). Sie können das Abo jederzeit im Bot beenden. Rechtsgrundlage ist Art. 6 Abs. 1 lit. b DSGVO.</p>
            </section>

            {/* Änderungen */}
            <section>
              <h2 className="text-xl font-semibold text-gray-900 mb-4">16. Änderungen dieser Datenschutzerklärung</h2>
              <p className="text-gray-700">Wir behalten uns vor, diese Datenschutzerklärung anzupassen, damit sie stets den aktuellen rechtlichen Anforderungen entspricht.</p>
              <p className="text-gray-500 text-sm mt-4">
                Stand: Dezember 2026
              </p>
            </section>

          </div>
        </div>
      </div>
    </div>
  );
}
