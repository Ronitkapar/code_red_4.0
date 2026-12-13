import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  AudioLines,
  Check,
  ChevronRight,
  CircleAlert,
  FileText,
  Mic,
  Pause,
  Phone,
  PhoneOff,
  Play,
  SendHorizontal,
  Settings2,
  Square,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import type { Navigate } from "./Desk";
import type { Hospital } from "./useHospital";
import type { Call } from "./useCall";
import { caller, Empty, human, ms, scenario, Tag, Toggle } from "./common";
import { SceneIcon, Signal } from "./Artwork";

function Timer({ start }: { start: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  const s = Math.max(0, Math.floor((now - start) / 1000));
  return (
    <span className="timer">
      <i className="dot green" />
      {String(Math.floor(s / 60)).padStart(2, "0")}:{String(s % 60).padStart(2, "0")}
    </span>
  );
}

type Props = { call: Call; h: Hospital; go: Navigate; settings: () => void };
export function VoiceDesk({ call: c, h, go, settings }: Props) {
  const p = c.selected;
  if (!p)
    return (
      <div className="panel">
        <Empty icon={AudioLines}>
          {h.error ? "Connect to the hospital API to load scenarios." : "Loading call scenarios…"}
        </Empty>
      </div>
    );
  return (
    <>
      <section className="scenarios" aria-label="Call scenarios">
        {h.profiles.map((item) => {
          const info = scenario(item);
          return (
            <button
              key={item.id}
              aria-pressed={item.id === p.id}
              disabled={c.active && item.id !== p.id}
              onClick={() => c.choose(item)}
              className="scenario"
            >
              <SceneIcon scene={item.scene} />
              <span className="radio">{item.id === p.id && <Check size={12} strokeWidth={3.4} />}</span>
              <strong>{info.title}</strong>
              <span>{item.scene === 3 ? "Emergency caller" : caller(item) + " · " + info.kind}</span>
            </button>
          );
        })}
      </section>
      {p.scene === 4 && !h.opd?.faults.hms_timeout && !h.opd?.doctors.some((d) => d.delay_mins) && (
        <button className="notice warn" onClick={() => go("opd")}>
          Simulate a timeout or a doctor delay before playing a line.<b>Open OPD controls →</b>
        </button>
      )}
      <div className="voice-grid">
        <section className="panel simulator">
          <div className="panel-head">
            <h2>
              <AudioLines />
              Call simulator
            </h2>
            <div className="actions">
              {c.live && <Timer start={c.started} />}
              {!c.active && c.lines.length > 0 && <small>Call ended</small>}
              <button
                className="icon"
                onClick={c.toggleSound}
                title={c.muted ? "Unmute call" : "Mute call"}
                aria-label={c.muted ? "Unmute call" : "Mute call"}
              >
                {c.muted ? <VolumeX /> : <Volume2 />}
              </button>
              <button className="icon" onClick={settings} title="Call settings" aria-label="Call settings">
                <Settings2 />
              </button>
            </div>
          </div>
          {c.notice && (
            <div className="notice warn" role="alert">
              {c.notice}
              <button className="icon" aria-label="Dismiss" onClick={c.dismiss}>
                <X size={16} />
              </button>
            </div>
          )}
          {!c.active && !c.lines.length ? (
            <div className="standby">
              <Signal />
              <h2>Ready to call</h2>
              <p className="caller-details">
                {p.scene === 3 ? "Unknown caller" : caller(p)}
                <i />
                {p.phone_masked}
                <i />
                {human(c.language || p.language)}
              </p>
              <div className="start-actions">
                <button className="button primary start" onClick={() => c.start()}>
                  <Phone fill="currentColor" />
                  Start call
                </button>
                <button className="button mobile-play" onClick={c.playAll}>
                  <Play />
                  Play script
                </button>
              </div>
            </div>
          ) : (
            <Conversation c={c} go={go} />
          )}
          <Composer key={p.id} c={c} />
        </section>
        <section className="panel script">
          <div className="panel-head">
            <h2>
              <FileText />
              Call script
            </h2>
            <button
              className="link play-all"
              title={c.auto ? "Pause after this line" : "Play the script automatically"}
              disabled={c.connecting || c.held || c.listening || (!c.auto && c.phase === "clip")}
              onClick={c.playAll}
            >
              {c.auto ? (
                <>
                  <Pause fill="currentColor" />
                  Pause
                </>
              ) : (
                <>
                  <Play fill="currentColor" />
                  {c.live && c.next > 0 && c.next < p.utterances.length ? "Continue" : "Play all"}
                </>
              )}
            </button>
          </div>
          <p className="script-intro">Play a line to speak as the caller.</p>
          <ol className="script-steps">
            {p.utterances.map((line, i) => {
              const title = scenario(p).steps[i] ?? line.hint;
              const current = c.playing === i;
              const done = c.sent.includes(i) && !current;
              return (
                <li key={i}>
                  <button
                    className={"step" + (current ? " current" : done ? " done" : "")}
                    disabled={!c.accepting || c.listening}
                    onClick={() => c.play(i)}
                  >
                    <span className="play-line">
                      {current ? <AudioLines /> : done ? <Check /> : <Play fill="currentColor" />}
                    </span>
                    <span>
                      <strong>{title}</strong>
                      <span>{line.text}</span>
                    </span>
                  </button>
                </li>
              );
            })}
          </ol>
          <div className="script-foot">
            <span>
              <Volume2 size={16} />
              Play caller audio
            </span>
            <Toggle label="Play caller audio" value={c.clips} onChange={c.setClips} />
          </div>
        </section>
      </div>
    </>
  );
}

function Composer({ c }: { c: Call }) {
  const [draft, setDraft] = useState("");
  const disabled = !c.accepting || c.listening;
  return (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        if (!disabled && draft.trim()) {
          c.send({ text: draft.trim() });
          setDraft("");
        }
      }}
    >
      <div className="compose-inner">
        <input
          value={draft}
          aria-label="Caller message"
          maxLength={1000}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={
            c.listening
              ? c.interim || "Listening…"
              : c.held
                ? "Waiting for staff"
                : "Type a message as the caller…"
          }
          disabled={!!c.held || c.listening}
        />
        <button
          type="button"
          className={"icon mic" + (c.listening ? " hot" : "")}
          title={
            c.listening
              ? "Stop microphone"
              : c.live
                ? "Speak as caller"
                : "Start a call to use the microphone"
          }
          aria-label={c.listening ? "Stop microphone" : "Speak as caller"}
          disabled={!c.live || (!c.listening && !c.accepting)}
          onClick={c.toggleMic}
        >
          {c.listening ? <Square fill="currentColor" /> : <Mic />}
        </button>
        <button className="icon send" aria-label="Send message" disabled={disabled || !draft.trim()}>
          <SendHorizontal />
        </button>
      </div>
    </form>
  );
}

function Conversation({ c, go }: { c: Call; go: Navigate }) {
  const scroll = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = scroll.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [c.lines, c.phase]);
  const patient = c.sessionInfo?.patient_id;
  return (
    <div className="conversation">
      <div className="call-summary">
        <span>
          {c.selected.scene === 3 ? "Unknown caller" : caller(c.selected)} ·{" "}
          {human(c.language || c.selected.language)}
        </span>
        {c.session && (
          <button className="link" onClick={() => go("monitor", c.session)}>
            Live monitor
            <ChevronRight size={15} />
          </button>
        )}
      </div>
      {c.held && (
        <button className="notice bad" onClick={() => go("monitor", c.session)}>
          <CircleAlert size={18} />
          {c.escalation?.status === "TAKEN_OVER" ? "Staff in control" : "Handoff requested"}
          <b>Review →</b>
        </button>
      )}
      <div ref={scroll} className="transcript" role="log" aria-label="Call transcript">
        {c.resumed && <small className="center">Previous conversation resumed</small>}
        {!c.lines.length && c.phase !== "clip" && (
          <div className="listen">
            <Signal active={c.listening} />
            <h3>{c.connecting ? "Connecting…" : c.listening ? "Listening…" : "Call connected"}</h3>
            <p>
              {c.connecting
                ? "Opening the voice channel"
                : c.listening
                  ? "Speak or tap the mic to stop."
                  : "Play a script line, type a message or turn on your mic."}
            </p>
          </div>
        )}
        {c.lines.map((line, i) => (
          <div className={"bubble " + line.role} key={i}>
            <small>
              {line.role === "patient" ? "Caller" : "AI receptionist"}
              {line.emotion && " · " + line.emotion}
              {line.role === "desk" && i === c.lines.length - 1 && c.phase === "reply" && !c.muted && (
                <span className="speaking">
                  <AudioLines size={14} /> Speaking
                </span>
              )}
            </small>
            <p>
              {line.text}
              {line.interrupted && <em> … Interrupted</em>}
            </p>
            {line.sources?.length ? <small>{line.sources.join(" · ")}</small> : null}
          </div>
        ))}
        {c.phase === "clip" && <small className="center">Playing caller audio…</small>}
        {c.phase === "waiting" && <small className="center">Waiting for the receptionist…</small>}
      </div>
      <div className="call-summary">
        <div className="actions">
          {c.reply && <Tag value={c.sessionInfo?.journey_state ?? c.reply.journey_state} />}
          {c.latency && (
            <small title="Latest response time · 1,500 ms p95 target">
              {ms(c.latency.total_e2e_ms ?? c.latency.total_ms)}
            </small>
          )}
          {patient && (
            <button className="link" onClick={() => go("messages", patient)}>
              WhatsApp
              <ArrowRight size={14} />
            </button>
          )}
        </div>
        <div className="actions">
          {c.active ? (
            <>
              {c.phase === "reply" && (
                <button className="link" onClick={c.cut}>
                  Interrupt
                </button>
              )}
              <button className="button danger" onClick={c.end}>
                <PhoneOff />
                {c.connecting ? "Cancel" : "End call"}
              </button>
            </>
          ) : (
            <button className="button primary" onClick={() => c.start()}>
              <Phone />
              New call
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
