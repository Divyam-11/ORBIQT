import type { Metadata } from "next";
import { Inter, Space_Grotesk } from "next/font/google";
import "./globals.css";
import { SideNav, TopNav } from "@/components/Navigation";
import { GlobalStateProvider } from "@/context/GlobalStateContext";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

const spaceGrotesk = Space_Grotesk({
  subsets: ["latin"],
  variable: "--font-space-grotesk",
});

export const metadata: Metadata = {
  title: "Satellite XAI Dashboard",
  description: "Orbital Command and XAI Simulator",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <head>
        <link
          href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=swap"
          rel="stylesheet"
        />
      </head>
      <body
        className={`${inter.variable} ${spaceGrotesk.variable} antialiased bg-space-slate-dark text-on-surface h-screen w-full overflow-hidden dot-matrix font-body-md selection:bg-secondary selection:text-on-secondary`}
      >
        <GlobalStateProvider>
          <TopNav />
          <SideNav />
          <div className="pl-64 pt-16 h-screen w-full flex flex-col">
            <main className="flex-1 overflow-y-auto px-8 pb-8 pt-12 flex flex-col gap-8 relative">
              {children}
            </main>
          </div>
        </GlobalStateProvider>
      </body>
    </html>
  );
}
