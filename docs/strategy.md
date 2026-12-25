# FaceTrack Strategy — The From-Scratch Rethink

**Status:** proposal · **Date:** 2026-12-25 · **Supersedes:** nothing (this project continues as-is; this doc charts where it evolves next)

**The question:** if we walked in today with only the concept — *"face attendance that connects to existing school management systems"* — and no code, what would the best solution look like, given how big tech countries and companies actually do it?

---

## 1. Landscape research

### How the US solved "connecting to SMS": standards, not adapters
The American K-12/higher-ed market does not build per-vendor SIS connectors. It speaks **OneRoster** (1EdTech/IMS Global): a REST + CSV specification for orgs, users, classes, enrollments, and grades, supported natively by PowerSchool, Infinite Campus, and others. Above it sit rostering middlewares (**Clever**: "schools sync once, apps sync with Clever"; **ClassLink**) and **LTI 1.3** for launching tools inside an LMS and passing results back. The pattern is decisive: *interoperability is inherited from the standard, not built per customer.*

- <https://www.1edtech.org/standards/oneroster>
- <https://www.imsglobal.org/activity/learning-tools-interoperability>

### India: centralized biometrics at national scale
**AEBAS** (Aadhaar Enabled Biometric Attendance System) verifies fingerprint/iris against the national Aadhaar identity database across government bodies. Lesson: where trusted identity infrastructure exists, attendance collapses into a thin verification layer. Limitation: it only works where that ID system exists and is trusted — not portable to our market.

- <https://attendance.gov.in/>

### China: the cautionary tale
"Smart classrooms" with face recognition plus behavior analysis drew global backlash, and China itself has since restricted facial recognition in schools, malls, and hotels. Surveillance-maximalism is not a product model — it is a reputational time bomb.

- <https://www.reuters.com/technology/china-curbing-facial-recognition-hotels-malls-schools-2023-08-08/>

### The EU: privacy architecture IS product strategy
GDPR enforcement has fined schools for biometric trials; France's CNIL ruled facial recognition experiments in high schools illegal. Any system sold to regulated institutions must be publicly defensible: consent, minimization, erasure, auditability.

- <https://www.cnil.fr/en/facial-recognition-cnil-considers-experimentation-high-schools-illegal>

### The product gap
Incumbents (ZKTeco/Hikvision terminals, Truein, KENT CamAttendance, Jibble, etc.) overwhelmingly do one loop — *detect → identify → timesheet*. Almost none offer deep roster sync, audit-grade receipts, consent management, liveness, or multi-tenant school structures. **Nobody owns "integrable + deployable-offline + defensible" at once.** That is the opening.

---

## 2. The debate: three architectures

### Architect A — "The Standards Purist"
Stop building custom adapters per school; it is a treadmill. Make FaceTrack a **OneRoster consumer** (rosters in from any compliant SIS) and an **LTI tool** (launch from Moodle/Canvas, pass attendance back as grades). Keep the flexible REST adapter only for homegrown systems. *Schools buy what fits, not what's flashiest.*

### Architect B — "The Edge-First Pragmatist"
Design for Bamenda, not Boston. **Offline-first**: cheap Android tablets / Raspberry Pis at classroom doors, enrollment + recognition on-device, store-and-forward sync. Face is one modality in a **fallback chain (QR badge → face → PIN)** so no legitimate student is ever blocked. Notifications over SMS, not just email. *If it doesn't work with 2 hours of internet a day and $50 hardware, it's a demo, not a product.*

### Architect C — "The Privacy Platform"
Schools get sued over biometrics. Sell **trust**: raw photos never leave the edge, encrypted templates, consent receipts, one-tap erasure with proof, inspector-verifiable audit trails — and **liveness as launch-blocking**, because one photo-of-a-photo scandal kills the company. *Compliance isn't overhead; it's the moat.*

---

## 3. Recommendation

**Blended roadmap, sequenced for our reality — deployability first, credibility alongside, standards as the parallel track, privacy throughout.**

Honest reasoning:

1. **Our core thesis is "connecting to existing SMS," and that layer already works** (REST + CSV adapters, HMAC webhooks, canonical diff). The marginal next win there is OneRoster — huge strategically, but most schools in our first market run homegrown systems, not PowerSchool. So: OneRoster as a *parallel* track, not the gate to first deployment.
2. **The gates to a first real deployment are credibility and deployability.** A system that can be spoofed with a printed photo (no liveness) or that dies without internet (no offline mode) or that blocks students when a camera fails (no fallback) will not survive contact with a real school. Those come first.
3. **Privacy leadership is already our most asymmetrical strength** (consent + DPA + erasure receipts + HMAC webhooks + tenancy — genuinely rare in this market). We don't need to pivot to it; we need to keep investing while competitors sleep on it.

### Sequenced roadmap

**Phase S1 — Shippable core (credibility + adoption gates)**
- S1.1 Liveness anti-spoofing (promote from Future roadmap → launch-blocking)
- S1.2 Multimodal fallback chain: QR badge → face → PIN at check-in
- S1.3 Claim-then-verify (1:1) mode alongside 1:N search (faster, more accurate, cheaper cameras, better optics than mass face-scanning)

**Phase S2 — Deployable anywhere (the regional moat)**
- S2.1 Offline-first edge: on-device recognition + store-and-forward sync
- S2.2 SMS/USSD notification fallback (promote the parked SMS/push item)
- S2.3 Parent/guardian absence alerts via SMS/WhatsApp (the feature families *feel*)

**Phase S3 — Integrable everywhere (the global moat, parallel track)**
- S3.1 OneRoster consumer (`one_roster` adapter type beside `rest`/`csv`)
- S3.2 LTI 1.3 tool provider (launch from Moodle/Canvas, attendance-as-grade passback)
- S3.3 Productized open API + webhooks so schools' own developers extend us

**Throughout — Privacy leadership (the permanent moat)**
- Raw-photo minimization at the edge, template portability, consent receipts
- Keep every new feature behind the existing audit/receipt machinery

### Mapping to the current build (what exists vs. what's new)

| Exists today (keep + extend) | New work |
|---|---|
| REST/CSV adapters, HMAC webhooks, canonical roster diff | OneRoster consumer, LTI tool |
| 1:N InsightFace recognition, embeddings, edge agent | Liveness, 1:1 mode, on-device offline matching |
| Consent, DPA, erasure receipts, audit trail, tenancy | Photo minimization, template portability |
| Email + in-app + WebSocket notifications | SMS/USSD + WhatsApp channels |
| Camera fleet, sessions studio, reporting | QR/PIN check-in flow, absence alerts |

### Deliberately NOT pursued
Surveillance-style behavior analysis (China model — reputational poison), national-ID coupling (India model — not portable), custom-adapter treadmill as the *only* integration story (loses to standards at scale).

---

## 4. Open questions
1. First deployment target: one university, or a pilot cluster of schools? (Sets S1 vs S2 urgency.)
2. Hardware budget per classroom door? (Sets the edge bill of materials.)
3. Which homegrown SMS must the REST adapter cover first? (Keeps S3 honest about local reality.)
4. Regulator posture on school biometrics in our target country? (Sizes the privacy investment.)
