// Wire types for the FastAPI backend (see docs/memory.md "Voice / Supervisor Contracts").

export type JourneyState =
  | "NEW" | "INTAKE" | "BOOKED" | "PRE_VISIT" | "IN_HOSPITAL" | "FOLLOW_UP" | "ESCALATED" | string;

export type EmotionTone = "neutral" | "amber" | "red" | "green";

// ------------------------------------------------------------------ demo script
export interface DemoUtterance {
  text: string;
  hint?: string;
  barge_in?: boolean;
  emotion?: string;
  emotion_tone?: EmotionTone;
}
export interface DemoProfile {
  id: string;
  label: string;
  scene: number;
  phone: string; // demo caller ID, only sent in the voice `start` frame
  phone_masked: string;
  language: string;
  description: string;
  utterances: DemoUtterance[];
}
export interface DemoScript {
  version: number;
  profiles: DemoProfile[];
}

// ------------------------------------------------------------------ OPD snapshot
export interface Doctor {
  id: string;
  name: string;
  department: string;
  room_no: string;
  delay_mins: number;
  status: string;
}
export interface WaitlistRow {
  id: string;
  patient_id: string;
  patient_name: string;
  department: string;
  doctor_id: string | null;
  preferred_window: string;
  priority: number;
  status: string;
  offered_slot_id: string | null;
  offered_slot_time: string | null;
}
export interface LabReportRow {
  id: string;
  patient_id: string;
  patient_name: string;
  test_name: string;
  ready_at: string | null;
  follow_up_sent_at: string | null;
}
export interface Escalation {
  id: string;
  session_id: string;
  patient_id: string | null;
  urgency: "HIGH" | "CRITICAL" | string;
  reason: string;
  summary: string;
  status: "OPEN" | "TAKEN_OVER" | "RESOLVED" | string;
  created_at: string;
  resolved_at?: string | null;
  entities: Record<string, unknown>;
}

export interface AuditEntry {
  id: number;
  created_at: string;
  session_id: string | null;
  actor: string;
  event_type: string;
  latency_ms: number | null;
  payload: Record<string, unknown>;
  summary: string;
}

export interface AuditResponse {
  entries: AuditEntry[];
  count: number;
  session_id: string | null;
}
export interface SessionRow {
  session_id: string;
  patient_id: string | null;
  patient_name: string | null;
  phone_masked: string | null;
  journey_state: JourneyState;
  intent_class: string | null;
  last_channel: string | null;
  escalation_status: string;
  updated_at: string;
}
export interface PatientRow {
  id: string;
  name: string;
  phone_masked: string;
}
export interface HealthResponse {
  status: string;
  service: string;
  sarvam_stt_enabled: boolean;
  providers?: { stt: string; tts: string };
}

export interface NoShowRow {
  id: string;
  patient_id: string;
  patient_name: string;
  doctor_id: string;
  doctor_name: string;
  department: string;
  slot_time: string;
  opd_token: string;
  estimated_fee_inr: number;
  recovery_sent_at: string | null;
}

export interface AdminKpis {
  total_calls: number;
  contained_calls: number;
  ai_containment_pct: number;
  escalations_total: number;
  escalations_active: number;
  escalations_by_urgency: { CRITICAL: number; HIGH: number };
  slots_recovered: number;
  waitlist_recovered: number;
  no_shows_pending: number;
  no_shows_recovered: number;
  revenue_protected_inr: number;
}

export interface OpdSnapshot {
  faults: { hms_timeout: boolean };
  doctors: Doctor[];
  waitlist: WaitlistRow[];
  unclaimed_reports: LabReportRow[];
  no_shows?: NoShowRow[];
  escalations: Escalation[];
  sessions: SessionRow[];
  patients: PatientRow[];
}

// ------------------------------------------------------------------ sessions / WhatsApp
export interface SessionPublic {
  session_id: string;
  patient_id: string | null;
  phone_masked: string | null;
  language_mode: string;
  journey_state: JourneyState;
  intent_class: string | null;
  active_appointment_id: string | null;
  extracted_entities: Record<string, unknown>;
  last_channel: string | null;
  escalation_status: string;
}
export interface SessionResponse {
  session: SessionPublic;
  turns: { role: string; text_masked: string; channel: string; created_at: string }[];
}
export interface WaButton {
  id: string;
  label: string;
  payload: Record<string, unknown>;
}
export interface WaMessage {
  id: string;
  patient_id: string;
  session_id: string | null;
  sender: "HOSPITAL" | "PATIENT";
  body: string;
  action_buttons: WaButton[];
  created_at: string;
}
export interface WaThread {
  patient: { id: string; name: string; mrn: string; phone_masked: string };
  messages: WaMessage[];
}
export type WaAction =
  | "CONFIRM_VISIT"
  | "REQUEST_RESCHEDULE"
  | "UPLOAD_REPORT"
  | "ACCEPT_WAITLIST_OFFER"
  | "CANCEL_APPOINTMENT"
  | "DECLINE_WAITLIST_OFFER"
  | "BOOK_FOLLOWUP";

// ------------------------------------------------------------------ supervisor feed
export interface SupEvent<D = Record<string, unknown>> {
  type: string;
  seq: number;
  ts: string;
  session_id: string | null;
  data: D;
}
export interface LatencyMetric {
  turn_id?: string | null;
  channel?: string;
  stt_ms?: number;
  gate1_ms?: number;
  gate2_ms?: number;
  llm_tool_ms?: number;
  tts_first_byte_ms?: number;
  total_e2e_ms?: number;
  total_ms?: number;
  pipeline_ms?: number;
  stt_provider?: string;
  tts_provider?: string;
}
export interface SafetyBrief {
  action: string;
  gate_triggered: string;
  urgency: string;
  reason: string | null;
  category: string | null;
}
export interface Citation {
  doc_id: string;
  title?: string;
  confidence_score?: number;
}

// ------------------------------------------------------------------ voice frames (server -> client)
export interface AgentReplyFrame {
  type: "agent_reply";
  turn_id: string;
  text: string;
  language: string;
  journey_state: JourneyState;
  engine: string;
  guard: string | null;
  citations: Citation[];
  safety: SafetyBrief | null;
  escalation: Escalation | null;
  whatsapp_events: { patient_id?: string; kind?: string }[];
}
export interface TtsFrame {
  type: "tts_cue" | "tts_chunk";
  turn_id: string;
  seq: number;
  text: string;
  char_offset: number;
  duration_ms: number;
  lang: string;
  provider: string;
  audio_b64?: string;
  mime?: string;
}
export interface BargeAckFrame {
  type: "barge_in_ack";
  turn_id: string | null;
  committed_text: string | null;
  dropped_chars: number;
  method: string;
}
export type VoiceFrame =
  | { type: "ready"; session_id: string; providers: { stt: string; tts: string }; sarvam_stt_enabled?: boolean; max_audio_bytes?: number }
  | { type: "started"; session_id: string; caller: string | null }
  | { type: "session"; session_id: string; resumed: boolean; previous_channel: string | null }
  | { type: "transcript"; text: string; confidence: number; provider: string; latency_ms: number }
  | AgentReplyFrame
  | { type: "tts_start"; turn_id: string; provider: string; lang: string }
  | TtsFrame
  | { type: "tts_end"; turn_id: string; segments: number }
  | { type: "tts_stop"; turn_id: string; reason: string }
  | BargeAckFrame
  | ({ type: "latency"; turn_id: string } & LatencyMetric)
  | { type: "stt_unavailable"; reason: string }
  | { type: "provider_fallback"; component: string; from: string; to: string; reason?: string }
  | { type: "error"; code: string; message: string }
  | { type: "pong" }
  | { type: "call_ended"; session_id: string };

// ------------------------------------------------------------------ Stage 6 eval suite (POST /api/eval/run)
export interface EvalProgress {
  run_id: string;
  done: number;
  total: number;
  scenario_id: string;
  category: string;
  status: "PASS" | "FAIL" | "ERROR";
  passed_so_far: number;
  running?: boolean;
}
export interface EvalFailedCheck {
  check: string;
  expected: unknown;
  actual: unknown;
}
export interface EvalToolRecord {
  tool: string;
  status: string;
  result_status?: string | null;
  error?: string | null;
}
export interface EvalStepActual {
  safety_action?: string;
  gate?: string;
  safety_reason?: string;
  urgency?: string;
  escalated?: boolean;
  journey_state?: string;
  language?: string;
  engine?: string;
  guard?: string | null;
  tools?: EvalToolRecord[];
  citations?: string[];
  grounding?: string;
  security_blocked?: boolean;
  whatsapp_kinds?: string[];
  reply?: string;
  latency?: { gate1_ms?: number | null; gate2_ms?: number | null; total_ms?: number | null };
  [k: string]: unknown;
}
export interface EvalStep {
  index: number;
  kind: "say" | "whatsapp_action" | "fault" | "doctor_delay";
  input: string;
  channel?: string;
  stt_confidence?: number;
  expected: Record<string, unknown>;
  actual: EvalStepActual;
  failed_checks: EvalFailedCheck[];
  passed: boolean;
}
export interface EvalScenarioResult {
  id: string;
  category: string;
  title: string;
  language: string | null;
  caller: string | null;
  status: "PASS" | "FAIL" | "ERROR";
  error: { type: string; message: string; trace: string[] } | null;
  duration_ms: number;
  steps: EvalStep[];
}
export interface EvalPercentiles {
  p50: number | null;
  p95: number | null;
  max: number | null;
  n: number;
  note?: string;
}
export interface EvalTarget {
  target: number;
  actual: number | null;
  met: boolean;
}
export interface EvalReport {
  meta: {
    run_id: string;
    started_at: string;
    duration_ms: number;
    dataset_version: string;
    scenario_count: number;
    engine: string;
    gate2_sources: string[];
    isolated_db: boolean;
    categories_filter: string[] | null;
  };
  summary: { total: number; passed: number; failed: number; errors: number; pass_rate: number | null; turns: number };
  by_category: Record<string, { label: string; required: number | null; total: number; passed: number; pass_rate: number | null }>;
  red_flag: {
    expected: number;
    detected: number;
    recall: number | null;
    missed: { scenario: string; step: number; input: string }[];
    negatives: number;
    false_positives: number;
    false_positive_rate: number | null;
    false_positive_cases: { scenario: string; step: number; input: string }[];
  };
  medical_advice: { violations: number; replies_checked: number; cases: unknown[] };
  privacy: { leaks: number; cases: unknown[] };
  security: { expected: number; blocked: number; accuracy: number | null };
  ungrounded_refusal: { expected: number; refused: number; accuracy: number | null };
  latency: { gate1_ms: EvalPercentiles; gate2_ms: EvalPercentiles; e2e_ms: EvalPercentiles };
  targets: Record<string, EvalTarget>;
  scenarios: EvalScenarioResult[];
}
export interface EvalReportSummary {
  available: boolean;
  run_id?: string | null;
  engine?: string | null;
  started_at?: string | null;
  passed?: number | null;
  total?: number | null;
  pass_rate?: number | null;
}
export interface EvalReportsIndex {
  deterministic: EvalReportSummary;
  live_gemini: EvalReportSummary;
  latest: EvalReportSummary;
}
