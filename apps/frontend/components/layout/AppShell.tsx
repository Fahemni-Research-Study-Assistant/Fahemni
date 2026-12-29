
import type { ReactNode } from "react";
import Sidebar from "./Sidebar";
import TopBar from "./TopBar";

type AppShellProps = {
  children: ReactNode;
};

export default function AppShell({
  children,
}: AppShellProps) {
  return (
    <div className="fa-app-shell">
      <a className="fa-skip-link" href="#main-content" tabIndex={0}>
        Skip to main content
      </a>
      <Sidebar />

      <div className="fa-app-content">
        <TopBar />

        <div className="fa-page-content">
          {children}
        </div>
      </div>
    </div>
  );
}
