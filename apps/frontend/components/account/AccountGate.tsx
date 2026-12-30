"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";

import AppShell from "../layout/AppShell";
import { currentAccount, signOut, type Account } from "./accountApi";
import { forgetLastPaper } from "../../app/workspace/lastPaper";

type AccountState = {
  account: Account | null;
  signedIn: (account: Account) => void;
  leave: () => Promise<void>;
};

const AccountContext = createContext<AccountState | null>(null);

export function useAccount(): AccountState {
  const state = useContext(AccountContext);
  if (!state) throw new Error("useAccount needs AccountGate.");
  return state;
}

/** Shows the app only to someone who is signed in, and the sign-in page to everyone else. */
export default function AccountGate({ children }: { children: ReactNode }) {
  const router = useRouter();
  const onLoginPage = usePathname() === "/login";
  // undefined: not known yet
  const [account, setAccount] = useState<Account | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);

  const check = useCallback(async (signal?: AbortSignal) => {
    try {
      const found = await currentAccount(signal);
      if (signal?.aborted) return;
      setFailed(false);
      setAccount(found);
    } catch {
      if (!signal?.aborted) setFailed(true);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the answer arrives later
    void check(controller.signal);
    // Signed out in another tab, or after 30 days: found out when the reader comes back.
    const again = () => { if (document.visibilityState === "visible") void check(controller.signal); };
    document.addEventListener("visibilitychange", again);
    return () => { controller.abort(); document.removeEventListener("visibilitychange", again); };
  }, [check]);

  useEffect(() => {
    if (account === null && !onLoginPage) router.replace("/login");
    if (account && onLoginPage) router.replace("/");
  }, [account, onLoginPage, router]);

  async function leave() {
    await signOut();
    forgetLastPaper();
    setAccount(null);
  }

  let page: ReactNode;
  if (account === undefined && failed) {
    page = (
      <main id="main-content" className="fa-login">
        <div role="alert" className="fa-panel text-center">
          <h1 className="fa-heading text-xl">Fahemni did not answer</h1>
          <p className="fa-muted mt-2 text-sm">Check that the app is running, then try again.</p>
          <button type="button" className="fa-button fa-button-primary mt-4" onClick={() => void check()}>Try again</button>
        </div>
      </main>
    );
  } else if (account && !onLoginPage) {
    page = <AppShell>{children}</AppShell>;
  } else if (account === null && onLoginPage) {
    page = children;
  } else {
    page = <main id="main-content" className="fa-login"><p role="status" className="fa-muted text-sm">Loading Fahemni...</p></main>;
  }

  return (
    <AccountContext.Provider value={{ account: account ?? null, signedIn: setAccount, leave }}>
      {page}
    </AccountContext.Provider>
  );
}
