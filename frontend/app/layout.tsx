import type { ReactNode } from "react";
import type { Metadata } from "next";

import "./globals.css";

export const metadata: Metadata = {
  title: "WhereNext AI — destination discovery",
  description:
    "Discover where to go next from your airport, flexible dates, budget and interests.",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-stone-950 text-stone-100 antialiased">{children}</body>
    </html>
  );
}
