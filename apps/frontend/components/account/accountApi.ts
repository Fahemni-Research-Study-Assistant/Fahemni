export type Account = { email: string; name: string };

/** The person who is signed in, or null. Fails when the app itself does not answer. */
export async function currentAccount(signal?: AbortSignal): Promise<Account | null> {
  const response = await fetch("/backend/auth/me", { cache: "no-store", signal });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`The server had a problem (HTTP ${response.status}).`);
  return response.json();
}

async function send(path: string, body: object): Promise<Account> {
  let response: Response;
  try {
    response = await fetch(`/backend/auth/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Fahemni did not answer. Check that the app is running.");
  }
  const data = await response.json().catch(() => null);
  if (response.ok && typeof data?.email === "string") return data;
  if (response.status === 422) {
    throw new Error("Check your details: a real email, and a password of at least 8 characters.");
  }
  throw new Error(typeof data?.detail === "string" ? data.detail : `The server had a problem (HTTP ${response.status}).`);
}

export const signIn = (email: string, password: string) => send("login", { email, password });
export const register = (name: string, email: string, password: string) => send("register", { name, email, password });

export async function signOut(): Promise<void> {
  const response = await fetch("/backend/auth/logout", { method: "POST" });
  if (!response.ok) throw new Error("Unable to sign out. Try again.");
}
