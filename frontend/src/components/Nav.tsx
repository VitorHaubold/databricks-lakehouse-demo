"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const VIEWS = [
  { href: "/", label: "Status" },
  { href: "/quality", label: "Pipeline quality" },
  { href: "/risk", label: "Stockout risk" },
];

export function Nav() {
  const pathname = usePathname();
  return (
    <nav className="nav" aria-label="App views">
      {VIEWS.map((view) => (
        <Link key={view.href} href={view.href} aria-current={pathname === view.href ? "page" : undefined}>
          {view.label}
        </Link>
      ))}
    </nav>
  );
}
