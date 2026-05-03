import type { Metadata } from "next";
import { Inter, Space_Grotesk } from "next/font/google";
import "./globals.css";
import { SideNav, TopNav } from "@/components/Navigation";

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
        className={`${inter.variable} ${spaceGrotesk.variable} antialiased text-on-background min-h-screen flex overflow-hidden font-body-md selection:bg-primary selection:text-on-primary`}
      >
        <SideNav />
        <div className="flex-1 flex flex-col min-h-screen relative">
          <TopNav />
          <main className="ml-64 mt-[72px] p-lg flex-1 overflow-y-auto h-[calc(100vh-72px)]">
            {children}
          </main>
        </div>
      </body>
    </html>
  );
}
