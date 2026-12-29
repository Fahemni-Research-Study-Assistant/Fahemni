
"use client";

import Link from "next/link";
import Image from "next/image";
import { useState } from "react";
import { usePathname } from "next/navigation";
import {
  House,
  FileText,
  PanelLeftClose,
  PanelLeftOpen,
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
  const [collapsed, setCollapsed] = useState(false);
  const toggleLabel = collapsed ? "Expand side menu" : "Shrink side menu";

  return (
    <aside className={`fa-sidebar ${collapsed ? "fa-sidebar-collapsed" : ""}`}>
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

        <div className="fa-brand-text">
          <span className="fa-brand-name">
            Fahemni
          </span>

          <span className="fa-brand-tagline">
            Research. Understand. Connect.
          </span>
        </div>
      </Link>

      <div className="fa-sidebar-divider" />

      <div className="fa-nav-top">
        <div className="fa-nav-label">
          Workspace
        </div>

        <button
          type="button"
          className="fa-collapse-button fa-sidebar-toggle"
          aria-label={toggleLabel}
          aria-expanded={!collapsed}
          title={toggleLabel}
          onClick={() => setCollapsed(!collapsed)}
        >
          {collapsed
            ? <PanelLeftOpen size={18} strokeWidth={1.7} aria-hidden="true" />
            : <PanelLeftClose size={18} strokeWidth={1.7} aria-hidden="true" />}
        </button>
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
                aria-label={label}
                title={collapsed ? label : undefined}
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
                  aria-hidden="true"
                />

                <span className="fa-nav-text">{label}</span>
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
