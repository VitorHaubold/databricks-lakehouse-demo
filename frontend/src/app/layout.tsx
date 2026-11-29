import type { ReactNode } from "react";
import { ConnectionPanel } from "@/components/ConnectionPanel";
import { Nav } from "@/components/Nav";
import { load } from "@/lib/server/problems";
import { getStatus } from "@/lib/server/rest";
import "./globals.css";

export const metadata = { title: "Stockout Radar" };
export const dynamic = "force-dynamic";

export default async function RootLayout({ children }: { children: ReactNode }) {
  const result = await load(getStatus);
  return (
    <html lang="en">
      <body>
        <div className="app">
          <aside className="side">
            <div className="brand">Stockout Radar</div>
            <Nav />
            <ConnectionPanel
              status={result.state === "ok" ? result.data : null}
              problem={result.state === "error" ? result.message : null}
            />
          </aside>
          <main className="main">{children}</main>
        </div>
      </body>
    </html>
  );
}
