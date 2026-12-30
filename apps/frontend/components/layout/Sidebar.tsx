"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import { House, FileText, Table2 } from "lucide-react";

const navigation = [
  { label: "Home", href: "/", icon: House },
  { label: "Paper", href: "/workspace", icon: FileText },
  { label: "Comparison", href: "/collections", icon: Table2 },
];

export default function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="fa-sidebar">
      <Link href="/" className="fa-brand">
        <Image src="/images/fahemni-logo.svg" alt="" width={30} height={38} className="shrink-0" />
        <span className="fa-brand-name">Fahemni</span>
      </Link>

      <nav className="fa-navigation" aria-label="Main navigation">
        {navigation.map(({ label, href, icon: Icon }) => {
          const active = href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link key={href} href={href} aria-current={active ? "page" : undefined}
              className={`fa-nav-link ${active ? "fa-nav-active" : ""}`}>
              <Icon size={20} strokeWidth={1.65} className="shrink-0" aria-hidden="true" />
              {label}
            </Link>
          );
        })}
      </nav>
    </aside>
  );
}
