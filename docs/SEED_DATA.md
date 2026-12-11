# Deterministic Seed Data Specification (`backend/seed.py`)

Every demo run resets to this exact hospital state (**Bengaluru Multi-Specialty Demo Hospital — ArogyaCare**) via `POST /api/admin/seed/reset` or `python -m backend.seed`.

## 1. Seeded Doctors & Departments (5 Doctors)
| ID | Name | Department | Room | Initial Delay |
| :--- | :--- | :--- | :--- | :--- |
| `doc_sharma` | Dr. Arvind Sharma | Cardiology | OPD-204 | 0 min |
| `doc_rao` | Dr. Meera Rao | Cardiology | OPD-206 | 0 min *(toggleable to 30 min OT delay in demo)* |
| `doc_nair` | Dr. Kavitha Nair | General Medicine | OPD-102 | 0 min |
| `doc_patel` | Dr. Rohan Patel | Orthopedics | OPD-301 | 0 min |
| `doc_iyer` | Dr. Lakshmi Iyer | Diagnostics / Pathology | Lab-G01 | 0 min |

## 2. Seeded Slots (Tomorrow `2026-12-01`)
- `doc_sharma`: `09:30` (OPEN), `10:00` (BOOKED by `pat_anita`), `11:30` (OPEN), `12:00` (OPEN), `16:00` (OPEN)
- `doc_rao`: `10:00` (BOOKED by `pat_suresh`), `10:30` (OPEN), `11:30` (OPEN)
- `doc_nair`: `09:30` (OPEN), `10:30` (OPEN), `15:00` (OPEN)
- `doc_patel`: `11:00` (OPEN), `14:30` (OPEN)

## 3. Seeded Patients (For Demo Journeys 1–4)
| Patient ID | MRN | Name | Phone | ABHA ID | Payer | Demo Role |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `pat_anita` | `MRN-2026-0101` | Anita Kulkarni | `+919845011223` | `91-4421-8890-1122` | Star Health TPA | **Journey 2 (Returning)**: Has `10:00` Dr. Sharma slot + Fasting Lipid Profile + ready lab report (`UNCLAIMED`) + prior WhatsApp confirmation. |
| `pat_suresh` | `MRN-2026-0102` | Suresh Gowda | `+919845022334` | `91-5510-3321-7788` | Self-Pay | **Journey 4 (Doctor Delay)**: Booked `10:00` with Dr. Rao; affected when supervisor toggles Dr. Rao 30-min OT delay. |
| `pat_priya` | `MRN-2026-0103` | Priya Menon | `+919845033445` | `None` | HDFC Ergo TPA | **Waitlist #1**: Waitlisted for Cardiology morning slot → automatically offered `pat_anita`'s freed `10:00` slot on reschedule! |
| `pat_vikram` | `MRN-2026-0104` | Vikram Singh | `+919845044556` | `91-7789-2211-9044` | Self-Pay | **Unclaimed Lab Follow-Up**: HbA1c & Thyroid report `READY` for 4 days with `follow_up_booked=false` → target for one-click AI Follow-Up. |
| *(Unregistered)* | — | Ramesh Verma | `+919845099887` | — | Star Health TPA | **Journey 1 (New Patient)**: Not in DB initially; registers live via Hinglish voice call. |

## 4. Approved Hospital Knowledge Base (`backend/data/hospital_kb.json`)
Include at least **12 vetted entries** with explicit `doc_id`s:
- `KB-PREP-01`: Fasting Lipid Profile & Blood Glucose (10–12 hrs fasting, plain water allowed, avoid morning tea/coffee).
- `KB-PREP-02`: Abdominal Ultrasound (6 hrs fasting + full bladder 1 hr prior).
- `KB-PREP-03`: Cardiac Treadmill Test / TMT (light meal 2 hrs prior, wear comfortable walking shoes, bring prior ECG).
- `KB-DOC-01`: Mandatory Documents (Govt ID / Aadhaar, ABHA ID optional, prior prescriptions/reports, TPA insurance card).
- `KB-POL-01`: OPD Timings & Walk-In Policy (Mon–Sat 8:30 AM–7:30 PM; Emergency 24/7 Ground Floor Wing A).
- `KB-POL-02`: Rescheduling & Cancellation Policy (Free reschedule up to 2 hrs before slot; freed slots auto-offered to waitlist).
- `KB-POL-03`: Lab Report Turnaround (Routine blood tests 4–6 hrs; imaging 24 hrs; delivered on WhatsApp & Ground Floor Lab Desk).
- `KB-POL-04`: Cashless TPA Pre-Authorization (Submit policy card 24 hrs ahead for planned procedures; TPA desk Room G-12).
- `KB-DIR-01`: Hospital Wayfinding (Cardiology 2nd Floor, General Medicine 1st Floor, Orthopedics 3rd Floor, Diagnostics Ground Floor).
- `KB-SAFE-01`: Non-Diagnostic Operations Policy (AI receptionist cannot diagnose, interpret lab values, or recommend medicines; clinical questions escalate to triage nurse).
