import { FilterXSS } from "xss";

/**
 * Bereinigt HTML vor dem Einsatz in dangerouslySetInnerHTML.
 *
 * Entfernt <script>, Event-Handler (onerror, onclick, …), javascript:-URLs und
 * andere XSS-Vektoren. Erlaubt nur eine sichere Teilmenge an Formatierungs-Tags.
 *
 * WICHTIG: Nutzt die reine JS-Bibliothek `xss` (kein jsdom). isomorphic-dompurify
 * zog serverseitig jsdom, dessen dynamische Abhängigkeiten von Vercels
 * File-Tracing nicht ins Serverless-Lambda übernommen wurden -> on-demand
 * gerenderte Seiten (neue/externe Stellen) warfen zur Laufzeit 500. `xss` läuft
 * identisch in Node (SSR/Serverless) und im Browser.
 *
 * Nutze das IMMER, wenn Inhalt aus der DB/aus Nutzer-/Scrape-/KI-Quellen als HTML
 * gerendert wird (Stellen-Texte, Blog). Niemals rohen Inhalt direkt in
 * dangerouslySetInnerHTML geben.
 */

// Erlaubte Tags -> jeweils erlaubte Attribute. `class` ist überall erlaubt
// (reines Styling, kein XSS-Vektor). Links dürfen zusätzlich href/target/rel.
const LINK_ATTRS = ["href", "target", "rel", "class"];
const CLASS_ONLY = ["class"];

const whiteList: Record<string, string[]> = {
  p: CLASS_ONLY, br: [], b: [], strong: [], i: [], em: [], u: [], s: [],
  ul: CLASS_ONLY, ol: CLASS_ONLY, li: CLASS_ONLY,
  h1: CLASS_ONLY, h2: CLASS_ONLY, h3: CLASS_ONLY, h4: CLASS_ONLY, h5: CLASS_ONLY, h6: CLASS_ONLY,
  a: LINK_ATTRS, span: CLASS_ONLY, div: CLASS_ONLY, blockquote: CLASS_ONLY, hr: [],
  table: CLASS_ONLY, thead: [], tbody: [], tr: [], th: CLASS_ONLY, td: CLASS_ONLY,
};

const filter = new FilterXSS({
  whiteList,
  // Nicht erlaubte Tags vollständig entfernen (statt escapen).
  stripIgnoreTag: true,
  // Inhalt von <script>/<style> mitsamt Tag verwerfen.
  stripIgnoreTagBody: ["script", "style"],
  // Kommentare entfernen.
  allowCommentTag: false,
});

export function sanitizeHtml(dirty: string | null | undefined): string {
  if (!dirty) return "";
  // `xss` entfernt standardmäßig on*-Handler, javascript:/vbscript:/data:-URLs
  // in href und alle nicht gelisteten Attribute/Tags.
  return filter.process(dirty);
}
