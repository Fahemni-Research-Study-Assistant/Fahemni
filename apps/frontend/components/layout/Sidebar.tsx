
"use client";

import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import {
  House,
  FileText,
  Table2,
} from "lucide-react";

const navigation = [
  {
    label: "Home",
    href: "/",
    icon: House,
  },
  {
    label: "Current Paper",
    href: "/workspace",
    icon: FileText,
  },
  {
    label: "Comparison",
    href: "/collections",
    icon: Table2,
  },
];

export default function Sidebar() {
  const pathname = usePathname();

  return (
    <aside className="fa-sidebar">
      {/* Custom Fahemni brand */}
      <Link href="/" className="fa-brand">
        <div className="fa-brand-icon">
          <Image
            src="/images/fahemni-logo.svg"
            alt=""
            width={39}
            height={49}
            className="shrink-0"
          />
        </div>

        <div>
          <span className="fa-brand-name">
            Fahemni
          </span>

          <span className="fa-brand-tagline">
            Research. Understand. Connect.
          </span>
        </div>
      </Link>

      <div className="fa-sidebar-divider" />

      <div className="fa-nav-label">
        Workspace
      </div>

      <nav
        className="fa-navigation"
        aria-label="Main navigation"
      >
        {navigation.map(
          ({ label, href, icon: Icon }) => {
            const active =
              href === "/"
                ? pathname === "/"
                : pathname === href ||
                  pathname.startsWith(`${href}/`);

            return (
              <Link
                key={href}
                href={href}
                aria-current={
                  active ? "page" : undefined
                }
                className={`fa-nav-link ${
                  active ? "fa-nav-active" : ""
                }`}
              >
                <Icon
                  size={20}
                  strokeWidth={1.65}
                />

                <span>{label}</span>
              </Link>
            );
          }
        )}
      </nav>

      <div className="fa-sidebar-bottom">
        <div className="fa-sidebar-quote">
          <Image
            src="/images/fahemni-logo.svg"
            alt=""
            width={23}
            height={29}
          />

          <p>
            Turn complex papers into
            clear understanding.
          </p>

          <span className="fa-quote-line" />
        </div>

        <div className="fa-sidebar-footer">
          Your personal research space
        </div>
      </div>
    </aside>
  );
}
