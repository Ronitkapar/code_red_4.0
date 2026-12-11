"use client";

// Unified 3-pane workspace: Voice Caller | WhatsApp Companion | Supervisor & OPD Console.
// No demo data lives here — everything comes from the FastAPI backend (seeded, resettable).

import { SupervisorPane } from "@/components/SupervisorPane";
import { TopBar } from "@/components/TopBar";
import { VoiceCallerPane } from "@/components/VoiceCallerPane";
import { WhatsAppPane } from "@/components/WhatsAppPane";
import { WorkspaceProvider } from "@/lib/workspace";

export default function Home() {
  return (
    <WorkspaceProvider>
      <div className="flex min-h-screen flex-col xl:h-screen">
        <TopBar />
        <main className="grid flex-1 gap-3 p-3 xl:min-h-0 xl:grid-cols-[minmax(340px,1fr)_380px_minmax(420px,1.25fr)]">
          <VoiceCallerPane />
          <WhatsAppPane />
          <SupervisorPane />
        </main>
      </div>
    </WorkspaceProvider>
  );
}
