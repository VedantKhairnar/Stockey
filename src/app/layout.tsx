import type { Metadata } from "next";
import "./styles.css";
import "./auth.css";
import "./workspace.css";
import "./opportunities.css";
import "./dashboard.css";
import "./research.css";
import "./assistant.css";
import "./ai-research.css";
import "./ai-brief.css";

export const metadata: Metadata = { title: "Stockey | Market intelligence", description: "Transparent market intelligence and model forecasts." };
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="en"><body>{children}</body></html>;
}
