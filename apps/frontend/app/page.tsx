
"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import FolderImport from "../components/FolderImport";

type HealthResponse = {
  status: string;
  service: string;
};

export default function Home() {
  const [apiStatus, setApiStatus] = useState("Checking...");

  useEffect(() => {
    let cancelled = false;

    async function checkHealth() {
      try {
        const response = await fetch("/backend/health", {
          cache: "no-store",
        });

        if (!response.ok) throw new Error("API unavailable");

        const data: HealthResponse = await response.json();

        if (!cancelled) {
          setApiStatus(
            data.status === "ok" ? "Connected" : "Unavailable"
          );
        }
      } catch {
        if (!cancelled) setApiStatus("Disconnected");
      }
    }

    checkHealth();

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className="min-h-screen bg-[#0B1026] px-6 py-12 text-white">
      <div className="mx-auto max-w-6xl">
        <header className="flex items-center justify-between border-b border-white/10 pb-6">
          <h1 className="text-3xl font-bold text-[#C4B5FD]">
            Fahemni
          </h1>

          <span className="text-sm text-slate-300">
            Research & Study Assistant
          </span>
        </header>

        <section className="py-24">
          <p className="mb-4 text-sm uppercase tracking-widest text-[#C4B5FD]">
            AI-powered research workspace
          </p>

          <h2 className="max-w-3xl text-5xl font-semibold leading-tight">
            Understand research papers,
            not just read them.
          </h2>

          <p className="mt-6 max-w-2xl text-lg text-slate-300">
            Import scientific papers, explore concepts,
            ask questions, and organize knowledge
            in one workspace.
          </p>

          {/* Workspace Navigation */}
          <div className="mt-8 flex flex-wrap items-center gap-4">
            <Link
              href="/workspace"
              className="inline-block rounded-xl bg-[#8B5CF6] px-6 py-3 font-medium text-white transition-colors hover:bg-[#7C3AED] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300 focus-visible:ring-offset-2 focus-visible:ring-offset-[#0B1026]"
            >
              Open Workspace
            </Link>

            <Link
              href="/collections"
              className="inline-block rounded-xl border border-violet-500/60 bg-violet-500/10 px-6 py-3 font-medium text-violet-300 transition-colors hover:border-violet-400 hover:bg-violet-500/20 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-300 focus-visible:ring-offset-2 focus-visible:ring-offset-[#0B1026]"
            >
              Open Collections
            </Link>
          </div>
        </section>

        <section className="grid gap-5 md:grid-cols-3">
          {[
            ["Paper Reader", "Study PDFs with source-linked explanations."],
            ["Concept Maps", "Explore relationships between research concepts."],
            ["Research Assistant", "Ask questions grounded in your sources."],
          ].map(([title, description]) => (
            <div
              key={title}
              className="rounded-2xl border border-white/10 bg-white/5 p-6"
            >
              <h3 className="text-xl font-semibold">
                {title}
              </h3>

              <p className="mt-3 text-slate-300">
                {description}
              </p>
            </div>
          ))}
        </section>

        <FolderImport />

        <footer className="mt-20 border-t border-white/10 pt-6 text-sm text-slate-400">
          API status: {apiStatus}
        </footer>
      </div>
    </main>
  );
}
