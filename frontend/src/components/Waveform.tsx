"use client";

import { useEffect, useRef } from "react";

import type { EmotionTone } from "@/lib/types";

/**
 * Live waveform. With a mic stream it draws the real signal (AnalyserNode); while the agent speaks it draws
 * a synthetic speech envelope; while the caller speaks it adapts energy & color to the caller's emotion.
 */
export function Waveform({
  stream,
  agentSpeaking,
  callerSpeaking = false,
  callerTone = "neutral",
  active,
}: {
  stream: MediaStream | null;
  agentSpeaking: boolean;
  callerSpeaking?: boolean;
  callerTone?: EmotionTone;
  active: boolean;
}) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const propsRef = useRef({ agentSpeaking, callerSpeaking, callerTone, active });
  propsRef.current = { agentSpeaking, callerSpeaking, callerTone, active };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx2d = canvas.getContext("2d");
    if (!ctx2d) return;
    let analyser: AnalyserNode | null = null;
    let audioCtx: AudioContext | null = null;
    let source: MediaStreamAudioSourceNode | null = null;
    if (stream) {
      try {
        audioCtx = new AudioContext();
        source = audioCtx.createMediaStreamSource(stream);
        analyser = audioCtx.createAnalyser();
        analyser.fftSize = 1024;
        source.connect(analyser);
      } catch {
        analyser = null;
      }
    }
    const buf = analyser ? new Uint8Array(analyser.fftSize) : null;
    let raf = 0;
    let t = 0;
    const draw = () => {
      const dpr = window.devicePixelRatio || 1;
      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
        canvas.width = Math.round(w * dpr);
        canvas.height = Math.round(h * dpr);
      }
      ctx2d.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx2d.clearRect(0, 0, w, h);
      const mid = h / 2;
      const { agentSpeaking: speaking, callerSpeaking: callerTalking, callerTone: tone, active: live } = propsRef.current;
      t += 1;

      let micLevel = 0;
      if (analyser && buf) {
        analyser.getByteTimeDomainData(buf);
        let sum = 0;
        for (let i = 0; i < buf.length; i++) sum += ((buf[i] - 128) / 128) ** 2;
        micLevel = Math.min(1, Math.sqrt(sum / buf.length) * 4);
      }
      const callerColor =
        tone === "red" ? "#DC2626" : tone === "amber" ? "#D97706" : tone === "green" ? "#059669" : "#0B2922";
      const bars = Math.max(24, Math.floor(w / 6));
      const bw = w / bars;
      for (let i = 0; i < bars; i++) {
        let amp: number;
        if (speaking) {
          const env = 0.45 + 0.35 * Math.sin(t / 9 + i / 3) * Math.sin(t / 23 + i / 7);
          amp = Math.abs(env) * (0.6 + 0.4 * Math.sin(i * 1.7 + t / 4));
        } else if (callerTalking) {
          const speed = tone === "red" ? 5 : tone === "amber" ? 7 : 9;
          const boost = tone === "red" ? 1.25 : tone === "amber" ? 1.1 : 1.0;
          const env = 0.48 + 0.38 * Math.sin(t / speed + i / 2.5) * Math.sin(t / 17 + i / 6);
          amp = Math.min(1, Math.abs(env) * (0.6 + 0.4 * Math.sin(i * 1.9 + t / 3)) * boost);
        } else if (analyser && buf) {
          const v = Math.abs(buf[Math.floor((i / bars) * buf.length)] - 128) / 128;
          amp = Math.min(1, v * 3 + micLevel * 0.3);
        } else {
          amp = live ? 0.06 + 0.04 * Math.sin(t / 15 + i / 2) : 0.03;
        }
        const bh = Math.max(2, amp * (h - 8));
        ctx2d.fillStyle = speaking ? "#0F766E" : callerTalking ? callerColor : analyser ? "#0369A1" : "#CBD7D1";
        ctx2d.globalAlpha = speaking || callerTalking || analyser ? 0.85 : 0.7;
        ctx2d.fillRect(i * bw + 1, mid - bh / 2, Math.max(1, bw - 2), bh);
      }
      ctx2d.globalAlpha = 1;
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(raf);
      source?.disconnect();
      audioCtx?.close().catch(() => undefined);
    };
  }, [stream]);

  return (
    <canvas
      ref={canvasRef}
      className="h-10 w-full rounded-xl bg-[#EEF3F0]"
      aria-label="Live audio waveform"
      role="img"
    />
  );
}
