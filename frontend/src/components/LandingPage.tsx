"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type PreviewId = "booking" | "whatsapp" | "handoff";

const PREVIEW_TABS: { id: PreviewId; label: string }[] = [
  { id: "booking", label: "Multilingual booking" },
  { id: "whatsapp", label: "WhatsApp continuity" },
  { id: "handoff", label: "Urgent nurse handoff" },
];

type JourneyId = "new" | "intake" | "booked" | "previsit" | "clinic" | "followup";

const JOURNEY_STEPS: {
  id: JourneyId;
  label: string;
  patientTitle: string;
  patientCopy: string;
  deskTitle: string;
  deskCopy: string;
}[] = [
  {
    id: "new",
    label: "New caller",
    patientTitle: "Natural greeting in English, Hindi, or Hinglish",
    patientCopy:
      "Callers speak normally without pressing keypad menus. ArogyaDesk recognizes returning patients by phone number or starts a quick registration.",
    deskTitle: "Instant caller context without exposing raw phone digits",
    deskCopy:
      "The supervision desk logs the session with masked contact details and prepares the right intake flow from the first sentence.",
  },
  {
    id: "intake",
    label: "Registration",
    patientTitle: "Fast phonetic confirmation for names and insurance",
    patientCopy:
      "New patients share their name, age, and insurance provider in a single sentence. The receptionist confirms details clearly before checking doctor schedules.",
    deskTitle: "Structured intake fields populated automatically",
    deskCopy:
      "Patient name, age, department preference, and TPA details appear in real time so front-desk staff never re-enter information.",
  },
  {
    id: "booked",
    label: "Booked",
    patientTitle: "Flexible slot changes even mid-sentence",
    patientCopy:
      "If a caller interrupts while morning slots are being listed to ask for an afternoon opening, ArogyaDesk stops immediately and checks the new time.",
    deskTitle: "Atomic slot locking with zero double bookings",
    deskCopy:
      "Once confirmed, the appointment slot is locked in the hospital schedule and an OPD token is issued right away.",
  },
  {
    id: "previsit",
    label: "Pre-visit",
    patientTitle: "Directions, token pass, and verified test prep on WhatsApp",
    patientCopy:
      "Patients receive their OPD token, floor directions, document checklist, and approved fasting instructions directly on WhatsApp.",
    deskTitle: "Automatic waitlist backfill when plans change",
    deskCopy:
      "If a patient shifts their appointment to the evening, the freed morning slot is immediately offered to the first patient on the waitlist.",
  },
  {
    id: "clinic",
    label: "In clinic",
    patientTitle: "Clear queue updates and proactive doctor delay alerts",
    patientCopy:
      "When a specialist is delayed by an emergency procedure, booked patients receive an automatic WhatsApp update with expected wait times and alternate options.",
    deskTitle: "One-click outpatient delay coordination",
    deskCopy:
      "Front-desk coordinators can trigger delay notifications across affected appointments from the outpatient operations panel.",
  },
  {
    id: "followup",
    label: "Follow-up",
    patientTitle: "Timely reminders for unclaimed lab reports",
    patientCopy:
      "Patients with ready diagnostic reports receive a polite WhatsApp reminder so follow-up consultations stay on schedule.",
    deskTitle: "Recover missed outpatient follow-ups",
    deskCopy:
      "Staff see unclaimed reports in one queue and can send an automated follow-up message in a single click.",
  },
];

function BrandMark({ className = "h-7 w-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" aria-hidden="true" className={className}>
      <rect width="32" height="32" rx="9" fill="#0B2922" />
      <path
        d="M8.5 16.5H11.5L13.5 11.5L16.2 21L18.8 14L20.6 16.5H23.5"
        stroke="#FFFFFF"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function LandingPage() {
  const [scrolled, setScrolled] = useState(false);
  const [preview, setPreview] = useState<PreviewId>("booking");
  const [journey, setJourney] = useState<JourneyId>("booked");

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 20);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const activeJourney = JOURNEY_STEPS.find((s) => s.id === journey) ?? JOURNEY_STEPS[0];

  return (
    <div className="min-h-screen bg-[#F7F9F8] text-[#0D1F1B]">
      {/* Fixed single-line desktop navigation */}
      <header
        className={`fixed inset-x-0 top-0 z-40 transition-colors duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] ${
          scrolled
            ? "border-b border-[#DDE6E1] bg-[#F7F9F8]/95 backdrop-blur-md"
            : "border-b border-transparent bg-transparent"
        }`}
      >
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 sm:h-18 sm:gap-6 sm:px-6">
          <Link href="/" className="flex items-center gap-2 whitespace-nowrap sm:gap-2.5">
            <BrandMark className="h-7 w-7 shrink-0 sm:h-8 sm:w-8" />
            <span className="font-display text-xl font-bold tracking-tight text-[#0D1F1B] sm:text-2xl">ArogyaDesk</span>
          </Link>

          <nav aria-label="Primary navigation" className="hidden items-center gap-8 md:flex">
            <a
              href="#capabilities"
              className="text-sm font-medium text-[#4B615A] transition-colors duration-200 hover:text-[#0D1F1B]"
            >
              Capabilities
            </a>
            <a
              href="#flow"
              className="text-sm font-medium text-[#4B615A] transition-colors duration-200 hover:text-[#0D1F1B]"
            >
              Patient flow
            </a>
            <a
              href="#safety"
              className="text-sm font-medium text-[#4B615A] transition-colors duration-200 hover:text-[#0D1F1B]"
            >
              Clinical safety
            </a>
          </nav>

          <Link
            href="/console"
            className="inline-flex h-10 shrink-0 items-center justify-center rounded-xl bg-[#0B2922] px-3.5 text-sm font-semibold whitespace-nowrap text-white transition-colors duration-200 hover:bg-[#143F35] sm:px-5"
          >
            Open Live Console
          </Link>
        </div>
      </header>

      <main>
        {/* Hero: bleeds to y = 0 behind borderless header */}
        <section
          className="relative overflow-hidden pt-32 pb-20 lg:pt-36 lg:pb-24"
          style={{
            background:
              "radial-gradient(ellipse 80% 50% at 50% 0%, rgba(15, 118, 110, 0.09), transparent 70%)",
          }}
        >
          <div className="mx-auto max-w-6xl px-6 text-center">
            <h1 className="mx-auto max-w-4xl font-display text-[clamp(3rem,6vw,5.25rem)] font-bold leading-[0.98] tracking-[-0.035em] text-[#0D1F1B]">
              Every hospital call answered in seconds
            </h1>
            <p className="mx-auto mt-5 max-w-[54ch] text-base leading-relaxed text-[#4B615A]">
              ArogyaDesk handles multilingual appointment booking, WhatsApp follow-ups, and urgent nurse escalations so
              your front desk never misses a patient.
            </p>
            <div className="mt-8 flex justify-center">
              <Link
                href="/console"
                className="inline-flex h-12 items-center justify-center rounded-xl bg-[#0B2922] px-7 text-base font-semibold text-white transition-colors duration-200 hover:bg-[#143F35]"
              >
                Open Live Console
              </Link>
            </div>

            {/* Wide interactive laptop workbench preview */}
            <div className="mx-auto mt-14 max-w-5xl overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white text-left shadow-[0_24px_64px_-24px_rgba(11,41,34,0.16)]">
              <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#DDE6E1] bg-[#F7F9F8] px-6 py-4">
                <p className="text-sm font-semibold text-[#0D1F1B]">Outpatient desk preview</p>
                <div
                  role="tablist"
                  aria-label="Workflow preview"
                  className="inline-flex flex-wrap rounded-xl bg-[#EEF3F0] p-1"
                >
                  {PREVIEW_TABS.map((tab) => {
                    const active = preview === tab.id;
                    return (
                      <button
                        key={tab.id}
                        type="button"
                        role="tab"
                        aria-selected={active}
                        onClick={() => setPreview(tab.id)}
                        className={`rounded-lg px-4 py-2 text-sm font-medium transition-colors duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] ${
                          active
                            ? "bg-white text-[#0D1F1B] shadow-sm"
                            : "text-[#4B615A] hover:text-[#0D1F1B]"
                        }`}
                      >
                        {tab.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              {preview === "booking" && (
                <div className="grid divide-y divide-[#DDE6E1] lg:grid-cols-2 lg:divide-x lg:divide-y-0">
                  <div className="space-y-4 p-6 lg:p-8">
                    <h3 className="text-base font-semibold text-[#0D1F1B]">Live Hinglish voice call</h3>
                    <div className="space-y-3">
                      <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-[#0B2922] px-4 py-3 text-base text-white">
                        Hello, mujhe kal subah Dr. Sharma ke paas cardiology appointment chahiye.
                      </div>
                      <div className="max-w-[88%] rounded-2xl rounded-bl-sm bg-[#EEF3F0] px-4 py-3 text-base text-[#0D1F1B]">
                        Dr. Sharma has morning slots at 9:30 AM and 11:30 AM tomorrow. Would you like 9:30 AM?
                      </div>
                      <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-[#0B2922] px-4 py-3 text-base text-white">
                        <span className="mb-1 block text-sm font-medium text-amber-200">
                          Caller interrupted mid-sentence
                        </span>
                        Actually 9:30 nahi, 11:30 ke baad koi slot hai?
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-col justify-between space-y-6 bg-[#FAFBFB] p-6 lg:p-8">
                    <div className="space-y-4">
                      <h3 className="text-base font-semibold text-[#0D1F1B]">Confirmed hospital booking</h3>
                      <div className="flex items-center justify-between rounded-xl bg-[#0B2922] px-5 py-4 text-white">
                        <span className="text-sm font-medium text-white/80">Issued OPD Token</span>
                        <span className="text-xl font-bold tabular-nums">OPD-C12</span>
                      </div>
                      <dl className="divide-y divide-[#DDE6E1] border-y border-[#DDE6E1] text-sm">
                        <div className="flex justify-between py-3">
                          <dt className="text-[#4B615A]">Patient</dt>
                          <dd className="font-semibold text-[#0D1F1B]">Ramesh Verma</dd>
                        </div>
                        <div className="flex justify-between py-3">
                          <dt className="text-[#4B615A]">Department</dt>
                          <dd className="font-semibold text-[#0D1F1B]">Cardiology, Dr. Sharma</dd>
                        </div>
                        <div className="flex justify-between py-3">
                          <dt className="text-[#4B615A]">Confirmed slot</dt>
                          <dd className="font-semibold text-[#0D1F1B] tabular-nums">11:30 AM</dd>
                        </div>
                      </dl>
                    </div>
                    <p className="text-sm text-[#4B615A]">
                      Slot locked atomically and synced to WhatsApp without asking the caller to repeat details.
                    </p>
                  </div>
                </div>
              )}

              {preview === "whatsapp" && (
                <div className="grid divide-y divide-[#DDE6E1] lg:grid-cols-2 lg:divide-x lg:divide-y-0">
                  <div className="space-y-4 p-6 lg:p-8">
                    <h3 className="text-base font-semibold text-[#0D1F1B]">WhatsApp companion thread</h3>
                    <div className="space-y-3 rounded-xl bg-[#F4F7F5] p-4">
                      <div className="max-w-[90%] rounded-2xl rounded-tl-sm border border-[#DDE6E1] bg-white px-4 py-3 text-base text-[#0D1F1B]">
                        <div className="mb-2 flex items-center justify-between rounded-lg bg-[#0B2922] px-3 py-2 text-white">
                          <span className="text-sm text-white/80">OPD Token</span>
                          <span className="text-base font-bold tabular-nums">OPD-C08</span>
                        </div>
                        Appointment updated to 4:00 PM with Dr. Sharma on Floor 2, Room 204. Lipid panel fasting
                        requires 10 to 12 hours with plain water allowed.
                      </div>
                      <div className="ml-auto max-w-[75%] rounded-2xl rounded-tr-sm bg-[#D9F2E6] px-4 py-3 text-base text-[#0D1F1B]">
                        Confirmed, thank you.
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-col justify-between space-y-6 bg-[#FAFBFB] p-6 lg:p-8">
                    <div className="space-y-4">
                      <h3 className="text-base font-semibold text-[#0D1F1B]">Waitlist recovery triggered</h3>
                      <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950">
                        <p className="font-semibold">Morning slot automatically offered to next waiting patient</p>
                        <p className="mt-1 text-emerald-900">
                          When Anita shifted from 10:00 AM to 4:00 PM, Priya Menon on the Cardiology waitlist received a
                          one-tap confirmation message for 10:00 AM.
                        </p>
                      </div>
                    </div>
                    <p className="text-sm text-[#4B615A]">
                      Voice calls and WhatsApp share a single patient timeline so reschedules update clinic capacity in
                      real time.
                    </p>
                  </div>
                </div>
              )}

              {preview === "handoff" && (
                <div className="grid divide-y divide-[#DDE6E1] lg:grid-cols-2 lg:divide-x lg:divide-y-0">
                  <div className="space-y-4 p-6 lg:p-8">
                    <h3 className="text-base font-semibold text-[#0D1F1B]">Urgent safety interception</h3>
                    <div className="space-y-3">
                      <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-[#0B2922] px-4 py-3 text-base text-white">
                        Doctor se jaldi baat karni hai, mere papa ke seene mein bahut bharipan hai aur paseena aa raha
                        hai.
                      </div>
                      <div className="rounded-2xl rounded-bl-sm border border-red-200 bg-red-50 px-4 py-3 text-base text-[#0D1F1B]">
                        I am connecting you to our nursing team right away. Please stay on the line, a nurse is joining
                        with your details.
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-col justify-between space-y-5 bg-[#FAFBFB] p-6 lg:p-8">
                    <div className="space-y-3 rounded-xl border-2 border-red-500 bg-red-50 p-5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-base font-semibold text-[#0D1F1B]">Warm handoff: Chest heaviness</span>
                        <span className="rounded-md bg-red-600 px-2.5 py-1 text-sm font-semibold text-white">
                          Critical
                        </span>
                      </div>
                      <ol className="list-inside list-decimal space-y-1 text-sm text-[#0D1F1B]">
                        <li>Caller reports father experiencing chest heaviness and sweating.</li>
                        <li>Automated booking paused immediately with zero medical advice given.</li>
                        <li>Ready for direct nurse takeover with full caller context.</li>
                      </ol>
                    </div>
                    <p className="text-sm text-[#4B615A]">
                      Nurses take over the call in one click without asking an anxious family member to repeat what
                      happened.
                    </p>
                  </div>
                </div>
              )}
            </div>
          </div>
        </section>

        {/* Section 2: Asymmetric Editorial Split */}
        <section id="capabilities" className="mx-auto max-w-6xl px-6 py-20 lg:py-24">
          <div className="grid items-center gap-12 lg:grid-cols-[0.95fr_1.05fr] lg:gap-16">
            <div>
              <h2 className="font-display text-[1.875rem] font-bold leading-[1.15] tracking-[-0.025em] text-[#0D1F1B]">
                One conversation from phone call to clinic door
              </h2>
              <p className="mt-4 max-w-[55ch] text-base leading-relaxed text-[#4B615A]">
                Hospitals handle hundreds of routine scheduling calls alongside urgent requests every morning.
                ArogyaDesk keeps both moving smoothly.
              </p>

              <div className="mt-8 divide-y divide-[#DDE6E1] border-y border-[#DDE6E1]">
                <div className="py-5">
                  <h3 className="text-base font-semibold text-[#0D1F1B]">
                    Natural Hindi, English, and Hinglish calls
                  </h3>
                  <p className="mt-1 text-base leading-relaxed text-[#4B615A]">
                    Callers can interrupt mid-sentence to adjust doctor slots, and the receptionist confirms changes
                    without restarting.
                  </p>
                </div>
                <div className="py-5">
                  <h3 className="text-base font-semibold text-[#0D1F1B]">
                    WhatsApp passes and visit preparation
                  </h3>
                  <p className="mt-1 text-base leading-relaxed text-[#4B615A]">
                    Confirmed bookings trigger instant OPD tokens, floor directions, and verified pre-test instructions
                    on WhatsApp.
                  </p>
                </div>
                <div className="py-5">
                  <h3 className="text-base font-semibold text-[#0D1F1B]">
                    Automatic waitlist recovery
                  </h3>
                  <p className="mt-1 text-base leading-relaxed text-[#4B615A]">
                    When a patient reschedules or cancels, the open slot is offered directly to the next waiting
                    patient.
                  </p>
                </div>
              </div>
            </div>

            <div className="overflow-hidden rounded-2xl border border-[#DDE6E1] bg-white shadow-[0_18px_48px_-24px_rgba(11,41,34,0.18)]">
              <img
                src="/images/hospital-desk.jpg"
                alt="Sunlit modern hospital reception desk with porcelain stone counter and warm wood slats"
                className="aspect-video w-full object-cover"
              />
            </div>
          </div>
        </section>

        {/* Section 3: Deep Pine Full-Bleed Patient Journey Band */}
        <section id="flow" className="bg-[#0B2922] py-20 text-white lg:py-24">
          <div className="mx-auto max-w-6xl px-6">
            <h2 className="max-w-2xl font-display text-[1.875rem] font-bold leading-[1.15] tracking-[-0.025em] text-white">
              How every patient request stays on track
            </h2>
            <p className="mt-3 max-w-[58ch] text-base leading-relaxed text-white/75">
              Select a stage to see how a patient moves from first phone call to completed follow-up without losing
              context between channels.
            </p>

            <div
              role="tablist"
              aria-label="Patient journey stages"
              className="mt-8 flex flex-wrap gap-1.5 rounded-2xl bg-white/10 p-1.5"
            >
              {JOURNEY_STEPS.map((step) => {
                const active = step.id === journey;
                return (
                  <button
                    key={step.id}
                    type="button"
                    role="tab"
                    aria-selected={active}
                    onClick={() => setJourney(step.id)}
                    className={`flex-1 rounded-xl px-4 py-2.5 text-sm font-semibold whitespace-nowrap transition-colors duration-200 ease-[cubic-bezier(0.22,1,0.36,1)] ${
                      active ? "bg-white text-[#0B2922]" : "text-white/80 hover:bg-white/10 hover:text-white"
                    }`}
                  >
                    {step.label}
                  </button>
                );
              })}
            </div>

            <div className="mt-8 grid divide-y divide-white/15 rounded-2xl border border-white/15 bg-white/[0.04] lg:grid-cols-2 lg:divide-x lg:divide-y-0">
              <div className="p-6 lg:p-8">
                <p className="text-sm font-medium text-emerald-300">What the patient experiences</p>
                <h3 className="mt-2 text-base font-semibold text-white">{activeJourney.patientTitle}</h3>
                <p className="mt-2 text-base leading-relaxed text-white/80">{activeJourney.patientCopy}</p>
              </div>
              <div className="p-6 lg:p-8">
                <p className="text-sm font-medium text-emerald-300">What your hospital desk sees</p>
                <h3 className="mt-2 text-base font-semibold text-white">{activeJourney.deskTitle}</h3>
                <p className="mt-2 text-base leading-relaxed text-white/80">{activeJourney.deskCopy}</p>
              </div>
            </div>
          </div>
        </section>

        {/* Section 4: Clinical Safety Boundary */}
        <section id="safety" className="mx-auto max-w-6xl px-6 py-20 lg:py-24">
          <h2 className="max-w-2xl font-display text-[1.875rem] font-bold leading-[1.15] tracking-[-0.025em] text-[#0D1F1B]">
            Clear boundaries between front desk and clinical care
          </h2>

          <div className="mt-8 grid divide-y divide-[#DDE6E1] border-y border-[#DDE6E1] lg:grid-cols-2 lg:divide-x lg:divide-y-0">
            <div className="py-8 lg:pr-10">
              <h3 className="text-base font-semibold text-[#0F766E]">Handled by ArogyaDesk</h3>
              <ul className="mt-4 space-y-3 text-base leading-relaxed text-[#4B615A]">
                <li>Appointment booking, rescheduling, and cancellation handling</li>
                <li>Approved hospital preparation guides such as fasting rules</li>
                <li>Live queue position updates and clinic floor directions</li>
                <li>Waitlist slot offers and unclaimed lab report reminders</li>
              </ul>
            </div>

            <div className="py-8 lg:pl-10">
              <h3 className="text-base font-semibold text-red-700">Escalated immediately to nurses</h3>
              <ul className="mt-4 space-y-3 text-base leading-relaxed text-[#4B615A]">
                <li>Chest heaviness, breathing difficulty, or acute pain</li>
                <li>Distressed callers or requests to speak directly with staff</li>
                <li>Any symptom or medication question outside hospital policy</li>
                <li>Hospital system timeouts where a human should verify slots</li>
              </ul>
            </div>
          </div>

          <p className="mt-6 max-w-[65ch] text-base leading-relaxed text-[#4B615A]">
            ArogyaDesk never offers diagnoses or medication advice, and caller phone numbers remain masked across
            supervisor screens.
          </p>
        </section>

        {/* Section 5: Closing Action Band */}
        <section className="border-t border-[#DDE6E1] bg-[#EEF3F0] py-20 text-center">
          <div className="mx-auto max-w-3xl px-6">
            <h2 className="font-display text-[1.875rem] font-bold leading-[1.15] tracking-[-0.025em] text-[#0D1F1B]">
              Try the live outpatient console
            </h2>
            <p className="mx-auto mt-3 max-w-[52ch] text-base leading-relaxed text-[#4B615A]">
              Place a Hinglish call, inspect WhatsApp continuity, test urgent nurse handoffs, and simulate outpatient
              delays.
            </p>
            <div className="mt-7 flex justify-center">
              <Link
                href="/console"
                className="inline-flex h-12 items-center justify-center rounded-xl bg-[#0B2922] px-7 text-base font-semibold text-white transition-colors duration-200 hover:bg-[#143F35]"
              >
                Launch Live Console
              </Link>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-[#DDE6E1] bg-[#F7F9F8]">
        <div className="mx-auto flex flex-wrap items-center justify-between gap-4 px-6 py-8 max-w-6xl">
          <Link href="/" className="flex items-center gap-2">
            <BrandMark className="h-7 w-7" />
            <span className="font-display text-lg font-bold text-[#0D1F1B]">ArogyaDesk</span>
          </Link>
          <nav aria-label="Footer navigation" className="flex flex-wrap items-center gap-6 text-sm text-[#4B615A]">
            <a href="#capabilities" className="transition-colors duration-200 hover:text-[#0D1F1B]">
              Capabilities
            </a>
            <a href="#flow" className="transition-colors duration-200 hover:text-[#0D1F1B]">
              Patient flow
            </a>
            <a href="#safety" className="transition-colors duration-200 hover:text-[#0D1F1B]">
              Clinical safety
            </a>
            <Link href="/console" className="font-semibold text-[#0F766E] transition-colors duration-200 hover:text-[#0B2922]">
              Live console
            </Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}
