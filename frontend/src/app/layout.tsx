import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";

import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "GADAP Mail — Painel Administrativo",
  description:
    "Gestor institucional de e-mails @gadap.com.br (Cloudflare Email Routing API v4, Supabase RLS + MFA aal2 e auditoria DNS).",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="pt-BR" className={`${inter.variable} ${jetbrainsMono.variable}`}>
      <body className="min-h-screen bg-[#071018] text-[#eef4fa] antialiased">{children}</body>
    </html>
  );
}
