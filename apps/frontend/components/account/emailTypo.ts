const PROVIDERS = ["gmail.com", "hotmail.com", "outlook.com", "yahoo.com", "icloud.com", "live.com"];

/** One letter missing, added, wrong, or two neighbours swapped. */
function oneSlip(typed: string, right: string): boolean {
  if (typed === right || Math.abs(typed.length - right.length) > 1) return false;
  let start = 0;
  while (start < typed.length && typed[start] === right[start]) start++;
  const a = typed.slice(start), b = right.slice(start);
  return a.slice(1) === b.slice(1) || a.slice(1) === b || a === b.slice(1) ||
    (a.length > 1 && a[0] === b[1] && a[1] === b[0] && a.slice(2) === b.slice(2));
}

/** The email that was probably meant, or null. A typo would make a second account by accident. */
export function meantEmail(email: string): string | null {
  const at = email.lastIndexOf("@");
  const domain = email.slice(at + 1).trim().toLowerCase();
  // Real providers that look like a typo of another one.
  if (at < 1 || PROVIDERS.includes(domain) || ["ymail.com", "mail.com", "email.com"].includes(domain)) return null;
  const right = PROVIDERS.find((provider) => oneSlip(domain, provider));
  return right ? `${email.slice(0, at).trim()}@${right}` : null;
}
