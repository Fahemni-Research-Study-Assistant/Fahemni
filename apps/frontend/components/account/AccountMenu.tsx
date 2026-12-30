"use client";

import { useState } from "react";
import { CircleUserRound, LogOut } from "lucide-react";

import { useAccount } from "./AccountGate";

export default function AccountMenu() {
  const { account, leave } = useAccount();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!account) return null;

  async function handleLeave() {
    setBusy(true);
    setError("");
    try {
      await leave();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to sign out. Try again.");
      setBusy(false);
    }
  }

  return (
    <div className="fa-account">
      {error && <span role="alert" className="text-red-800">{error}</span>}
      <span className="fa-account-name" title={account.email}>
        <CircleUserRound size={18} strokeWidth={1.6} className="shrink-0" aria-hidden="true" />
        <span className="truncate">{account.name}</span>
      </span>
      <button type="button" disabled={busy} onClick={() => void handleLeave()} className="fa-account-leave">
        <LogOut size={15} aria-hidden="true" />
        Sign out
      </button>
    </div>
  );
}
