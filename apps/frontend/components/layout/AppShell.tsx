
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
