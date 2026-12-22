import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  {
    rules: {
      // Daten-Laden beim Mount (useEffect -> loadX() -> setLoading(true)) und das
      // einmalige Lesen von localStorage/Browser-Sprache nach der Hydration sind
      // hier bewusst so gebaut (u. a. AuthContext, Google-Login, Cookie-Banner).
      // Sichtbar lassen, aber nicht als Fehler werten.
      "react-hooks/set-state-in-effect": "warn",
      // src/lib/api.js ist untypisiertes JS; die verbliebenen `any` stehen für
      // API-Antworten. Echte Abhilfe = API-Schicht typisieren (eigenes Projekt).
      "@typescript-eslint/no-explicit-any": "warn",
    },
  },
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
]);

export default eslintConfig;
