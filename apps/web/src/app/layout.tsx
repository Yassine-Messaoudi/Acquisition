import type { Metadata } from "next";
import type { ReactNode } from "react";
import { GeistSans } from "geist/font/sans";
import { GeistMono } from "geist/font/mono";
import { I18nProvider } from "@/lib/i18n";
import "./globals.css";

export const metadata: Metadata = {
  title: "Clientward",
  description: "Geographic business intelligence and client acquisition.",
  robots: { index: false, follow: false },
};

// Applies the saved theme (light unless the owner chose dark) and the navigation rail state before the first paint.
const THEME_BOOT = `try{var t=localStorage.getItem("caw_theme");if(t!=="dark")t="light";document.documentElement.dataset.theme=t;if(localStorage.getItem("cw_rail")==="open")document.documentElement.dataset.rail="open"}catch(e){}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_BOOT }} />
      </head>
      <body>
        <I18nProvider>{children}</I18nProvider>
      </body>
    </html>
  );
}
