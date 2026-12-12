"use client";

// Laptop-first 2-column desktop console: Voice Desk on the left, unified Supervisor / WhatsApp / OPD / Eval tabs on the right.

import { SupervisorPane } from "@/components/SupervisorPane";
import { TopBar } from "@/components/TopBar";
import { VoiceCallerPane } from "@/components/VoiceCallerPane";
import { WorkspaceProvider } from "@/lib/workspace";

export default function ConsolePage() {
  return (
    <WorkspaceProvider>
      <div className="flex min-h-screen flex-col bg-[#F7F9F8] lg:h-screen lg:overflow-hidden">
        <TopBar />
        <main className="grid flex-1 gap-4 p-4 lg:min-h-0 lg:grid-cols-[minmax(420px,0.92fr)_minmax(540px,1.28fr)]">
          <VoiceCallerPane />
          <SupervisorPane />
        </main>
      </div>
    </WorkspaceProvider>
  );
}
