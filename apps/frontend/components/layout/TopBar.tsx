"use client";

import { usePathname } from "next/navigation";

import AccountMenu from "../account/AccountMenu";

export default function TopBar() {
  const pathname = usePathname();

  // These pages put their own tools in the bar.
  if (pathname.startsWith("/workspace") || pathname.startsWith("/collections")) return null;

  return (
    <header className="fa-home-account">
      <AccountMenu />
    </header>
  );
}
