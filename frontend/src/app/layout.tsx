import type { Metadata } from "next";
import "@fontsource-variable/inter";
import "./globals.css";
import "./voice.css";
import "./views.css";

export const metadata: Metadata = {
  title: "Voice desk · ArogyaDesk",
  description: "A multilingual hospital reception demo for calls, messages and outpatient operations.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
