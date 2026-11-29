import type { ReactNode } from "react";

export const metadata = { title: "Stockout Radar" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
