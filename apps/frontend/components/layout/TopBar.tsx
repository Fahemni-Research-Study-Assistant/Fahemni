
"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  ChevronRight,
  House,
  Sprout,
} from "lucide-react";

export default function TopBar() {
  const pathname = usePathname();

  const pageName = pathname.startsWith("/workspace")
    ? "Current Paper"
    : pathname.startsWith("/collections")
      ? "Comparison"
      : "Home";

  return (
    <header className="fa-topbar">
      <nav className="fa-breadcrumb" aria-label="Breadcrumb">
        <Link href="/" aria-label="Home">
          <House size={17} strokeWidth={1.7} aria-hidden="true" />
        </Link>

        <ChevronRight size={15} aria-hidden="true" />

        <span>Workspace</span>

        <ChevronRight size={15} aria-hidden="true" />

        <span className="fa-breadcrumb-current" aria-current="page">
          {pageName}
        </span>
      </nav>

      <div className="fa-topbar-brand">
        <Sprout size={19} strokeWidth={1.6} aria-hidden="true" />
        <span>Fahemni Research Studio</span>
      </div>
    </header>
  );
}
