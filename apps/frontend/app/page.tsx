"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, BookOpen, Table2 } from "lucide-react";

const actions = [
  {
    href: "/workspace",
    title: "Study a paper",
    description: "Chat, notes, key terms, concept map and audio.",
    icon: BookOpen,
    background: "#dce6f0",
    color: "#345577",
  },
  {
    href: "/collections",
    title: "Compare papers",
    description: "The answers from all your papers in one table.",
    icon: Table2,
    background: "#dfeee8",
    color: "#326c58",
  },
];

export default function Home() {
  // Only a problem is worth telling.
  const [offline, setOffline] = useState(false);

  useEffect(() => {
    const controller = new AbortController();

    fetch("/backend/health", { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        const data = response.ok ? await response.json() : null;
        if (!controller.signal.aborted) setOffline(data?.status !== "ok");
      })
      .catch(() => {
        if (!controller.signal.aborted) setOffline(true);
      });

    return () => controller.abort();
  }, []);

  return (
    <main id="main-content" tabIndex={-1} className="fa-home">
      {offline && (
        <p role="alert" className="rounded-xl border border-[#e9c4c8] bg-[#fdf0f0] p-3 text-sm text-[#943743]">
          Fahemni is not answering right now. Wait a moment, then reload the page.
        </p>
      )}

      <section className="fa-panel fa-home-hero">
        <h1 className="fa-home-title">
          Understand research papers,{" "}
          <span className="block italic text-[#596f8a]">not just read them.</span>
        </h1>
      </section>

      <div className="fa-home-actions">
        {actions.map(({ href, title, description, icon: Icon, background, color }) => (
          <Link key={href} href={href} className="fa-panel fa-home-action">
            <span className="fa-icon-tile" style={{ background, color }}>
              <Icon size={26} strokeWidth={1.6} aria-hidden="true" />
            </span>
            <span className="min-w-0 flex-1">
              <strong>{title}</strong>
              <span className="fa-home-action-text">{description}</span>
            </span>
            <ArrowRight size={20} className="shrink-0" aria-hidden="true" />
          </Link>
        ))}
      </div>
    </main>
  );
}
