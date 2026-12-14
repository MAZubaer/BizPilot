import type { Metadata, Viewport } from "next";
import { Inter, JetBrains_Mono, Space_Grotesk } from "next/font/google";
import "./globals.css";

// Self-hosted by next/font (no request to Google from the browser). Variable fonts: the weights
// used (Inter 400-600, Space Grotesk 500-600, JetBrains Mono 400-500) come from one file each.
const inter = Inter({ subsets: ["latin"], variable: "--font-inter", display: "swap" });
const spaceGrotesk = Space_Grotesk({ subsets: ["latin"], variable: "--font-space-grotesk", display: "swap" });
const jetbrainsMono = JetBrains_Mono({ subsets: ["latin"], variable: "--font-jetbrains-mono", display: "swap" });

export const metadata: Metadata = {
  title: "BizPilot · AI Copilot for Business",
  description: "Multi-agent AI copilot for business (demo with fictional data)",
};

export const viewport: Viewport = { themeColor: "#07090d" };

// Runs before the first paint: the saved theme, else dark (the default). No light/dark flash.
const THEME_SCRIPT = `(function(){var t;try{t=localStorage.getItem("bizpilot.theme")}catch(e){}document.documentElement.setAttribute("data-theme",t==="light"?"light":"dark")})()`;

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      data-theme="dark"
      className={`h-full antialiased ${inter.variable} ${spaceGrotesk.variable} ${jetbrainsMono.variable}`}
      suppressHydrationWarning
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="h-full">{children}</body>
    </html>
  );
}
