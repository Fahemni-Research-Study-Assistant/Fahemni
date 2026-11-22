
"use client";

import { useEffect, useState } from "react";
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

        if (!response.ok) {
          throw new Error("API unavailable");
        }

        const data: HealthResponse = await response.json();

        if (!cancelled) {
          setApiStatus(
            data.status === "ok" ? "Connected" : "Unavailable"
          );
        }
      } catch {
        if (!cancelled) {
          setApiStatus("Disconnected");
        }
      }
    }

    void checkHealth();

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

          <button
            type="button"
            disabled
            className="mt-8 rounded-xl bg-[#8B5CF6] px-6 py-3 font-medium opacity-60"
          >
            Open Workspace — Coming Soon
          </button>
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
              <h3 className="text-xl font-semibold">{title}</h3>
              <p className="mt-3 text-slate-300">{description}</p>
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
