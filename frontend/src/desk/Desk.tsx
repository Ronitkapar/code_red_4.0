"use client";

import { useEffect, useRef, useState } from "react";
import {
  Activity,
  BookOpen,
  ChevronRight,
  ClipboardCheck,
  Headset,
  Hospital as HospitalIcon,
  Menu,
  MessageCircle,
  PanelLeft,
  Phone,
  RotateCcw,
  ScrollText,
  Settings2,
} from "lucide-react";
import { API_BASE, postJSON, errorText } from "@/lib/api";
import { Dialog, ErrorLine, Toggle, scenario, human } from "./common";
import { useHospital, type Hospital } from "./useHospital";
import { useCall, type Call } from "./useCall";
import { VoiceDesk } from "./VoiceDesk";
import { Supervision, Audit } from "./Supervision";
import { Messages } from "./Messages";
import { Operations } from "./Operations";
import { Evaluations } from "./Evaluations";

const pages = {
  voice: [Headset, "Voice desk", "Simulate a patient call with the AI receptionist."],
  monitor: [Activity, "Live monitor", "Review conversations, track decisions and take over escalated calls."],
  messages: [MessageCircle, "WhatsApp", "See the hospital’s messages and reply as a patient in the demo."],
  opd: [HospitalIcon, "OPD operations", "Manage outpatient delays, waitlist offers and follow-ups."],
  evaluations: [
    ClipboardCheck,
    "Evaluations",
    "Test the receptionist on isolated scenarios without changing the demo.",
  ],
  audit: [ScrollText, "Audit log", "Inspect recent hospital events with sensitive details masked."],
} as const;
export type View = keyof typeof pages;
export type Navigate = (view: View, id?: string) => void;

export default function Desk() {
  const hospital = useHospital();
  // A demo reset is the only server event that discards the entire desk, including active audio.
  return <Workspace key={hospital.epoch} hospital={hospital} />;
}
function Workspace({ hospital: h }: { hospital: Hospital }) {
  const [view, setView] = useState<View>("voice");
  const [modal, setModal] = useState<"guide" | "settings" | "reset" | "menu" | null>(null);
  const [collapsed, setCollapsed] = useState(false);
  const [patient, setPatient] = useState("");
  const [review, setReview] = useState("");
  const [audit, setAudit] = useState("");
  const [resetting, setResetting] = useState(false);
  const [error, setError] = useState("");
  const call = useCall(h);
  const heading = useRef<HTMLHeadingElement>(null);
  const alerts = h.opd?.escalations.filter((e) => e.status !== "RESOLVED") ?? [];
  const connected = h.connected && !h.error;
  useEffect(() => {
    function readHash() {
      const hash = location.hash.slice(1);
      setView(Object.hasOwn(pages, hash) ? (hash as View) : "voice");
    }
    readHash();
    window.addEventListener("hashchange", readHash);
    return () => window.removeEventListener("hashchange", readHash);
  }, []);
  useEffect(() => {
    document.title = pages[view][1] + " · ArogyaDesk";
    window.scrollTo(0, 0);
    heading.current?.focus({ preventScroll: true });
    if (view !== "voice") call.stopMic();
  }, [view]);
  const go: Navigate = (page, id) => {
    if (page === "monitor") setReview(id ?? (alerts[0]?.session_id || call.session));
    if (page === "messages") setPatient(id ?? call.sessionInfo?.patient_id ?? patient);
    if (page === "audit") setAudit(id ?? "");
    setModal(null);
    if (page !== view) location.hash = page;
    setView(page);
  };
  async function reset() {
    setResetting(true);
    setError("");
    try {
      await postJSON("/api/admin/seed/reset");
      if (!h.connected) h.reset();
      setModal(null);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setResetting(false);
    }
  }
  const sidebar = (
    <>
      <div className="brand-row">
        <a href="#voice" onClick={() => go("voice")} className="brand" aria-label="ArogyaDesk voice desk">
          <img src="/icon.svg" alt="" width="34" height="34" />
          <span>ArogyaDesk</span>
        </a>
        <button
          className="icon collapse"
          aria-label={collapsed ? "Expand navigation" : "Collapse navigation"}
          onClick={() => setCollapsed((v) => !v)}
        >
          <PanelLeft size={17} />
        </button>
      </div>
      <nav aria-label="Main navigation">
        {(["Workspace", "Review"] as const).map((name, i) => (
          <div className="nav-section" key={name}>
            <p className="eyebrow">{name}</p>
            {(Object.keys(pages) as View[]).slice(i ? 4 : 0, i ? 6 : 4).map((key) => {
              const [Icon, label] = pages[key];
              return (
                <a
                  className="nav-item"
                  key={key}
                  href={"#" + key}
                  title={label}
                  aria-label={label}
                  aria-current={view === key ? "page" : undefined}
                  onClick={(e) => {
                    if (e.ctrlKey || e.metaKey || e.shiftKey) return;
                    e.preventDefault();
                    go(key);
                  }}
                >
                  <Icon />
                  <span>{label}</span>
                  {key === "monitor" && alerts.length > 0 && <b className="count">{alerts.length}</b>}
                  {key === "voice" && call.active && <i className="dot green" />}
                </a>
              );
            })}
          </div>
        ))}
      </nav>
      <div className="nav-bottom">
        <button
          className="nav-item"
          aria-label="Voice settings"
          title="Voice settings"
          onClick={() => setModal("settings")}
        >
          <Settings2 />
          <span>Voice settings</span>
        </button>
        <button
          className="nav-item"
          aria-label="Demo guide"
          title="Demo guide"
          onClick={() => setModal("guide")}
        >
          <BookOpen />
          <span>Demo guide</span>
        </button>
        <div className="workspace-id" title="Hospital demo">
          <div className="hospital-mark">
            <HospitalIcon />
          </div>
          <div>
            <strong>Demo hospital</strong>
            <small>Local workspace</small>
          </div>
        </div>
      </div>
    </>
  );
  return (
    <div className={"app" + (collapsed ? " compact" : "")}>
      <aside className="sidebar">{sidebar}</aside>
      <main className="main">
        <header className="page-head">
          <div>
            <div className="title-line">
              <button
                className="icon mobile-menu"
                aria-label="Open navigation"
                onClick={() => setModal("menu")}
              >
                <Menu />
              </button>
              <h1 tabIndex={-1} ref={heading}>
                {pages[view][1]}
              </h1>
            </div>
            <p>{pages[view][2]}</p>
          </div>
          <div className="head-actions">
            <span className="connection" role="status">
              <i className={"dot " + (connected ? "green" : "amber")} />
              {connected ? "Connected" : h.error ? "Offline" : "Connecting"}
            </span>
            <button
              className="button"
              aria-label="Reset demo"
              onClick={() => {
                setError("");
                setModal("reset");
              }}
              disabled={!h.opd}
            >
              <RotateCcw />
              Reset demo
            </button>
          </div>
        </header>
        {h.error && (
          <div className="notice bad" role="alert">
            Hospital data unavailable. Check the API at {API_BASE}.
            <button className="link" onClick={h.retry}>
              Retry
            </button>
          </div>
        )}
        {!h.connected && h.opd && (
          <div className="notice warn">
            Live updates paused. Reconnecting…
            <button className="link" onClick={h.retry}>
              Refresh data
            </button>
          </div>
        )}
        {view !== "voice" && call.active && (
          <button className="notice call-return" onClick={() => go("voice")}>
            <Phone size={17} />
            Call in progress · Return to voice desk
            <ChevronRight size={16} />
          </button>
        )}
        {view !== "monitor" &&
          alerts.length > 0 &&
          !(view === "voice" && alerts.length === 1 && call.held) && (
            <button className="notice bad" onClick={() => go("monitor", alerts[0].session_id)}>
              {alerts.length} active handoff{alerts.length > 1 ? "s" : ""}
              <b>Review in live monitor →</b>
            </button>
          )}
        {h.opd?.faults.hms_timeout && view !== "opd" && (
          <button className="notice warn" onClick={() => go("opd")}>
            Hospital system timeout is simulated.<b>Manage in OPD →</b>
          </button>
        )}

        <div hidden={view !== "voice"}>
          <VoiceDesk h={h} call={call} go={go} settings={() => setModal("settings")} />
        </div>
        {view === "monitor" && <Supervision h={h} selected={review} select={setReview} go={go} />}
        {view === "messages" && <Messages h={h} selected={patient} select={setPatient} />}
        {view === "opd" && <Operations h={h} go={go} />}
        {view === "audit" && <Audit h={h} selected={audit} select={setAudit} />}
        <Evaluations h={h} visible={view === "evaluations"} />
      </main>
      {modal === "menu" && (
        <Dialog title="ArogyaDesk" close={() => setModal(null)}>
          <div className="nav-drawer">{sidebar}</div>
        </Dialog>
      )}
      {modal === "settings" && (
        <Dialog title="Voice settings" close={() => setModal(null)}>
          <Settings call={call} />
        </Dialog>
      )}
      {modal === "guide" && (
        <Dialog title="Demo guide" close={() => setModal(null)}>
          <p>
            Pick a scenario and choose <b>Play all</b> to hear both sides of the call. For manual control,
            start a call and use the mic, type, or play one line at a time.
          </p>
          <div className="guide">
            {h.profiles.map((p) => (
              <button
                key={p.id}
                disabled={call.active}
                onClick={() => {
                  call.choose(p);
                  go("voice");
                }}
              >
                <span>
                  <b>{scenario(p).title}</b>
                  <small>
                    {[
                      "Register a caller, interrupt the slot list and confirm the booking in WhatsApp.",
                      "Move an existing visit and check who receives the freed slot in OPD operations.",
                      "Send an urgent request, then take over the call in Live monitor.",
                      "Turn on a hospital timeout in OPD operations. Try a request, then clear the timeout and simulate a delay.",
                    ][p.scene - 1] ?? p.description}
                  </small>
                </span>
                <ChevronRight size={16} />
              </button>
            ))}
          </div>
          <p>
            Follow the same patient in <b>Live monitor</b> and <b>WhatsApp</b>. Use <b>OPD operations</b> for
            delays and follow-ups. Reset the demo between runs to restore the original slots.
          </p>
          <small>
            Use fictional data only. The hospital and WhatsApp are simulated. This demo cannot provide medical
            advice or reach emergency services.
          </small>
        </Dialog>
      )}
      {modal === "reset" && (
        <Dialog title="Reset the demo?" close={() => !resetting && setModal(null)}>
          <p>
            This ends all active calls, removes changes to the demo records and restores the original
            appointments and messages for everyone connected.
          </p>
          <ErrorLine error={error} />
          <div className="actions">
            <button className="button" disabled={resetting} onClick={() => setModal(null)}>
              Cancel
            </button>
            <button className="button danger" disabled={resetting} onClick={reset}>
              {resetting ? "Resetting…" : "Reset demo"}
            </button>
          </div>
        </Dialog>
      )}
    </div>
  );
}

function Settings({ call: c }: { call: Call }) {
  return (
    <div className="settings">
      <label className="setting">
        <span>
          Recognition language
          <small>{c.active ? "End the call to change languages." : "For microphone input"}</small>
        </span>
        <select disabled={c.active} value={c.language} onChange={(e) => c.setLanguage(e.target.value)}>
          <option value="">Scenario ({human(c.selected?.language)})</option>
          <option value="en">English</option>
          <option value="hi">Hindi</option>
          <option value="hinglish">Hinglish</option>
        </select>
      </label>
      <label className="setting">
        <span>
          Speech recognition
          <small>{c.serverSpeech ? "Use the browser or Sarvam." : "Sarvam requires a server API key."}</small>
        </span>
        <select
          disabled={c.listening}
          value={c.mode}
          onChange={(e) => c.setProvider(e.target.value as "browser" | "sarvam")}
        >
          <option value="browser">Browser</option>
          <option disabled={!c.serverSpeech} value="sarvam">
            Sarvam
          </option>
        </select>
      </label>
      <div className="setting">
        <span>
          Auto interrupt<small>Keep the browser mic on between turns. Use headphones to prevent echo.</small>
        </span>
        <Toggle
          label="Auto interrupt"
          value={c.interrupt}
          disabled={c.mode !== "browser" || c.listening}
          onChange={c.setInterrupt}
        />
      </div>
      <div className="setting">
        <span>
          Call sound<small>Play speech during the demo.</small>
        </span>
        <Toggle label="Call sound" value={!c.muted} onChange={c.toggleSound} />
      </div>
      <div className="setting">
        <span>
          Caller recordings<small>Play the recorded lines before sending them.</small>
        </span>
        <Toggle label="Caller recordings" value={c.clips} onChange={c.setClips} />
      </div>
    </div>
  );
}
