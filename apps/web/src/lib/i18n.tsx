"use client";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

type Lang = "en" | "fr";

const dict: Record<string, { en: string; fr: string }> = {
  "nav.overview": { en: "Overview", fr: "Vue d'ensemble" },
  "nav.prospects": { en: "Prospects", fr: "Prospects" },
  "nav.map": { en: "Map", fr: "Carte" },
  "nav.imports": { en: "Imports", fr: "Imports" },
  "nav.sources": { en: "Sources", fr: "Sources" },
  "nav.outbox": { en: "Outbox", fr: "Envois" },
  "nav.campaigns": { en: "Campaigns", fr: "Campagnes" },
  "nav.mail": { en: "Mail transport", fr: "Transport e-mail" },
  "nav.inbox": { en: "Inbox", fr: "Réception" },
  "nav.projects": { en: "Projects", fr: "Projets" },
  "nav.payments": { en: "Payments", fr: "Paiements" },
  "nav.reports": { en: "Reports", fr: "Rapports" },
  "nav.data": { en: "Data & backups", fr: "Données et sauvegardes" },
  "nav.setup": { en: "Setup", fr: "Configuration" },
  "nav.diagnostics": { en: "Diagnostics", fr: "Diagnostic" },
  "action.signout": { en: "Sign out", fr: "Se déconnecter" },
  "action.save": { en: "Save", fr: "Enregistrer" },
  "action.cancel": { en: "Cancel", fr: "Annuler" },
  "mail.pause": { en: "Pause mail", fr: "Suspendre l'envoi" },
  "mail.resume": { en: "Resume mail", fr: "Reprendre l'envoi" },
  "unknown": { en: "Unknown", fr: "Inconnu" },
  "overview.title": { en: "Overview", fr: "Vue d'ensemble" },
  "overview.empty": {
    en: "No prospects yet. Start by recording a permitted source, then import a CSV or add a business manually.",
    fr: "Aucun prospect. Commencez par enregistrer une source autorisée, puis importez un CSV ou ajoutez une entreprise.",
  },
};

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: (k: string) => string }>({
  lang: "en",
  setLang: () => {},
  t: (k) => k,
});

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>("en");
  useEffect(() => {
    // English only for now: ignore a French choice saved by an earlier version.
    localStorage.removeItem("caw_lang");
    document.documentElement.lang = "en";
  }, []);
  const setLang = (l: Lang) => {
    localStorage.setItem("caw_lang", l);
    document.documentElement.lang = l;
    setLangState(l);
  };
  const t = (k: string) => dict[k]?.[lang] ?? k;
  return <Ctx.Provider value={{ lang, setLang, t }}>{children}</Ctx.Provider>;
}

export const useI18n = () => useContext(Ctx);
