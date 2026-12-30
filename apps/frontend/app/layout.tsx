
import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import AccountGate from "../components/account/AccountGate";
import "./globals.css";
import "@xyflow/react/dist/style.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Fahemni | Research & Study Assistant",
  description:
    "An AI-powered research assistant for reading, understanding, and organizing scientific papers.",
};

export default function RootLayout({
  children,
}: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="min-h-full">
        <AccountGate>{children}</AccountGate>
      </body>
    </html>
  );
}
