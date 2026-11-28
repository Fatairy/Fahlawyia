import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "VIP | Virtual Interview Patient",
  description: "AI-powered virtual patient simulator for medical history training.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body suppressHydrationWarning>
        <header className="site-header">
          <div className="frame header-inner">
            <Link className="brand" href="/" aria-label="VIP home">
              <span className="brand-mark" aria-hidden="true">+</span>
              <span>VIP</span>
              <span className="brand-sub">Virtual Interview Patient</span>
            </Link>
            <nav className="nav-links" aria-label="Primary navigation">
              <Link className="nav-pill" href="/">Home</Link>
              <Link className="nav-pill" href="/student">Student</Link>
              <Link className="nav-pill" href="/doctor">Doctor</Link>
            </nav>
          </div>
        </header>
        <main className="frame">{children}</main>
      </body>
    </html>
  );
}