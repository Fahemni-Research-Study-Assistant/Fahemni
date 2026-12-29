
"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  BookOpen,
  Network,
  Sparkles,
  Layers,
  Activity,
  Sprout,
} from "lucide-react";

type HealthResponse = {
  status: string;
  service: string;
};

const features = [
  {
    title: "Paper Reader",
    description:
      "Study research papers with source-linked explanations and an integrated reading workspace.",
    icon: BookOpen,
    background: "#dce6f0",
    color: "#345577",
  },
  {
    title: "Concept Maps",
    description:
      "Explore relationships between research concepts and build a deeper understanding of scientific ideas.",
    icon: Network,
    background: "#dcd4ed",
    color: "#665185",
  },
  {
    title: "Research Assistant",
    description:
      "Ask questions grounded in your sources and work through complex academic information.",
    icon: Sparkles,
    background: "#f0d6c5",
    color: "#98664d",
  },
];

export default function Home() {
  const [apiStatus, setApiStatus] =
    useState("Checking...");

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

        const data: HealthResponse =
          await response.json();

        if (!cancelled) {
          setApiStatus(
            data.status === "ok"
              ? "Connected"
              : "Unavailable"
          );
        }
      } catch {
        if (!cancelled) {
          setApiStatus("Disconnected");
        }
      }
    }

    checkHealth();

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main id="main-content" tabIndex={-1} className="fa-home">
      {/* Hero section */}
      <section className="fa-panel fa-home-hero">
        <div className="flex items-center gap-2 fa-home-eyebrow">
          <Sprout size={17} strokeWidth={1.6} />
          Your personal research workspace
        </div>

        <h1 className="fa-home-title">
          Understand research papers,
          <br />
          <span className="italic text-[#71839b]">
            not just read them.
          </span>
        </h1>

        <p className="fa-home-description">
          Discover scientific knowledge, explore concepts,
          ask meaningful questions, and organize your research
          in one thoughtfully designed workspace.
        </p>

        {/* Main navigation actions */}
        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            href="/workspace" tabIndex={0}
            className="fa-button fa-button-primary"
          >
            <BookOpen size={18} />
            Open workspace
            <ArrowRight size={16} />
          </Link>

          <Link
            href="/collections" tabIndex={0}
            className="fa-button fa-button-secondary"
          >
            <Layers size={18} />
            Explore collections
          </Link>
        </div>

        {/* Live API connection status */}
        <div className="mt-6 flex items-center gap-2 text-xs text-[#596779]">
          <span
            className={`h-2 w-2 rounded-full ${
              apiStatus === "Connected"
                ? "bg-emerald-500"
                : apiStatus === "Checking..."
                  ? "bg-amber-400"
                  : "bg-red-400"
            }`}
          />
          Research API: {apiStatus}
        </div>
      </section>

      {/* Feature cards */}
      <section className="fa-feature-grid">
        {features.map(
          ({
            title,
            description,
            icon: Icon,
            background,
            color,
          }) => (
            <article
              key={title}
              className="fa-panel fa-feature-card"
            >
              <div
                className="fa-icon-tile"
                style={{ background, color }}
              >
                <Icon size={24} strokeWidth={1.6} />
              </div>

              <h3>{title}</h3>

              <p>{description}</p>
            </article>
          )
        )}
      </section>

      {/* Footer */}
      <footer className="fa-home-footer">
        <span>
          Fahemni · Research. Understand. Connect.
        </span>

        <span className="flex items-center gap-2">
          <Activity size={15} />
          API status: {apiStatus}
        </span>
      </footer>
    </main>
  );
}
