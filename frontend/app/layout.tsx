import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "VIP | Virtual Interview Patient",
  description: "Practise a focused history with a fictional patient.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header className="site-header">
          <div className="frame header-inner">
            <Link className="brand" href="/" aria-label="VIP case selection">
              <span className="brand-mark" aria-hidden="true">+</span>
              VIP <span className="brand-name">Virtual Interview Patient</span>
            </Link>
            <span className="simulation-label">Clinical simulation</span>
          </div>
        </header>
        <main className="frame">{children}</main>
      </body>
    </html>
  );
}
