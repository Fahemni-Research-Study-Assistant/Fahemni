"use client";

import Image from "next/image";
import { useRef, useState } from "react";

import { useAccount } from "../../components/account/AccountGate";
import { register, signIn } from "../../components/account/accountApi";
import { meantEmail } from "../../components/account/emailTypo";

const FIELD = "mt-1 w-full rounded-lg border border-[#91a4b9] bg-white px-3 py-2.5 text-sm text-[#172b43]";

export default function LoginPage() {
  const { signedIn } = useAccount();
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [typo, setTypo] = useState<{ typed: string; meant: string } | null>(null);
  const emailField = useRef<HTMLInputElement>(null);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    const value = (name: string) => String(form.get(name) ?? "");
    if (creating && value("password") !== value("again")) {
      setError("The two passwords are not the same.");
      return;
    }
    const meant = creating ? meantEmail(value("email")) : null;
    // Asked once: pressing the button again keeps the address as it is.
    if (meant && typo?.typed !== value("email")) {
      setError("");
      setTypo({ typed: value("email"), meant });
      return;
    }
    setTypo(null);
    setBusy(true);
    setError("");
    try {
      signedIn(creating
        ? await register(value("name"), value("email"), value("password"))
        : await signIn(value("email"), value("password")));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign in.");
      setBusy(false);
    }
  }

  return (
    <main id="main-content" className="fa-login">
      <section className="fa-panel w-full max-w-[420px]">
        <div className="flex items-center gap-3">
          <Image src="/images/fahemni-logo.svg" alt="" width={39} height={49} />
          <div>
            <p className="fa-heading text-xl">Fahemni</p>
            <p className="fa-muted text-xs">Research. Understand. Connect.</p>
          </div>
        </div>

        <h1 className="fa-heading mt-6 text-2xl">{creating ? "Create your account" : "Welcome back"}</h1>
        <p className="fa-muted mt-1 text-sm">
          {creating ? "Your papers, notes and chats stay saved, and only you can see them." : "Sign in to open your papers."}
        </p>

        <form className="mt-5 space-y-4 text-sm" onSubmit={submit}>
          {creating && (
            <label className="block font-medium">Name
              <input name="name" required maxLength={80} autoComplete="name" className={FIELD} />
            </label>
          )}
          <label className="block font-medium">Email
            <input ref={emailField} name="email" type="email" required maxLength={254} autoComplete="email" className={FIELD} />
          </label>
          <label className="block font-medium">Password
            <input name="password" type="password" required minLength={creating ? 8 : undefined} maxLength={200}
              autoComplete={creating ? "new-password" : "current-password"}
              aria-describedby={creating ? "password-help" : undefined} className={FIELD} />
          </label>
          {creating && (
            <>
              <p id="password-help" className="fa-muted !mt-1 text-xs">At least 8 characters.</p>
              <label className="block font-medium">Password again
                <input name="again" type="password" required maxLength={200} autoComplete="new-password" className={FIELD} />
              </label>
            </>
          )}
          {typo && (
            <div role="alert" className="rounded-lg bg-[#fff6e5] px-3 py-2 text-[#80551f]">
              <p className="break-words">Is your email right? You typed <strong>{typo.typed}</strong>.</p>
              <button type="button" className="mt-1 break-all text-left font-semibold underline"
                onClick={() => {
                  if (emailField.current) emailField.current.value = typo.meant;
                  setTypo(null);
                }}>
                Use {typo.meant}
              </button>
              <p className="mt-1 text-xs">If it is right, press Create account again.</p>
            </div>
          )}
          {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-red-800">{error}</p>}
          <button type="submit" disabled={busy} className="fa-button fa-button-primary w-full">
            {busy ? "Please wait..." : creating ? "Create account" : "Sign in"}
          </button>
        </form>

        <p className="mt-5 text-center text-sm">
          {creating ? "Already have an account?" : "New to Fahemni?"}{" "}
          <button type="button" className="font-semibold text-[#665185] underline" disabled={busy}
            onClick={() => { setCreating(!creating); setError(""); setTypo(null); }}>
            {creating ? "Sign in" : "Create an account"}
          </button>
        </p>
      </section>
    </main>
  );
}
