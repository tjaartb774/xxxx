# R-Tech — Product Parking Lot

This doc captures product ideas that are NOT being built right now but should be considered later. Add to it freely — review periodically when picking the next thing to build.

---

## Service 3 (parked) — Debt Collection Workflow Platform

### One-line description
A debt collection workflow, staff, and communication management platform that handles the full collections lifecycle from soft contact through pre-legal and legal processes.

### Source notes (raw, as provided)

> Manages debt collection workflows, staff, and the communication required to ensure successful debt recovery.
>
> Includes SMS, email and WhatsApp functionality and a digital imaging module allowing true paperless functionality.
>
> Integrates with all dialer types available in South Africa to ensure a productive Call Centre environment. Functionality is not limited to the Call Centre industry.
>
> Accommodates all call centre, pre-legal and legal processes and effortlessly handles volumes of matters at a time.

### Why it fits R-Tech's positioning

- **Same buyer segment.** Debt collection agencies are already prime customers for Service 1 (mandate capture) and Service 2 (mandate verification). A workflow platform deepens the relationship from a R5-per-mandate utility into a per-seat-per-month workflow tool.
- **Mandate-aware.** Every collection matter has a mandate behind it. R-Tech already verifies and captures those mandates. The workflow platform consumes them as the source of truth for which debits to pursue, which to dispute, which to write off.
- **Compliance edge.** SA debt collection is heavily regulated (NCA, DCA, POPIA). A workflow tool built from a RegTech foundation can offer real-time compliance checks (allowed contact hours, prescription periods, demand letter format requirements) that generic CRM tools cannot.
- **Network effect with Service 1+2.** Mandates captured via R-Tech flow into the collection workflow with full audit trail. Disputes raised during collection can be defended via Service 2 in seconds.

### Why it's parked (not built now)

- **Adjacent but bigger.** This is a workflow platform with multi-user collaboration, telephony integration, document management, scheduling — significantly larger than the verification + capture services.
- **Different sales motion.** Per-seat workflow tools sell to ops directors, not compliance officers. Different buyer, longer sales cycle, more onboarding friction.
- **Competitive market.** Existing players: **Excalibur, Trace Africa, NuPay, Universal Software, Intec Systems, Symbiosis, Webcollect**. Some are entrenched at large agencies. Entering this market needs a clear wedge — the "RegTech-first" angle is plausible but unproven.
- **Resource burn.** Realistic build is 6-12 months minimum to MVP. R-Tech's runway and focus is better spent winning on Service 1+2 first.

### What we'd build (when un-parked)

Initial scope, roughly prioritised:

| Module | Why |
|---|---|
| **Matter management** | Core unit of work. Each "matter" is one debt being pursued. Status, history, assignments, notes. |
| **Workflow engine** | Configurable stage progression: soft contact → demand → pre-legal → legal → judgement → recovery. Per-customer workflows. |
| **Communication module** | SMS, email, WhatsApp integration. Templated messages with merge fields. Inbound capture. Per-channel preferences per debtor. |
| **Dialer integration** | Plug-ins for predictive/preview/manual dialers used in SA: Avaya, Genesys, Plumvoice, Connex, Vicidial. |
| **Document management** | Upload, OCR, tagging, retrieval. Affidavits, payment proofs, debtor correspondence. |
| **Compliance guardrails** | Allowed contact hours, prescription deadlines, NCA Section 129 letter requirements, POPIA consent records. |
| **Reporting & dashboards** | Productivity per agent, recovery rate per portfolio, days-in-stage distribution. |
| **Mandate linkage** | Pull mandate evidence from R-Tech Services 1 & 2 directly into matter file when needed. |
| **Pre-legal & legal workflow** | Letter of demand templates, summons drafting, court date tracking, judgement capture. |
| **Trust account integration** | Recordkeeping for Section 78 trust account compliance (where applicable). |

### Key decisions to make later

When un-parking, these are the load-bearing decisions:

1. **Build vs. integrate?** Some modules (telephony, WhatsApp Business API) are better integrated than rebuilt — partner with Twilio, Infobip, etc.
2. **SaaS vs. on-prem?** Large agencies often want on-prem or private cloud; SMEs prefer SaaS. R-Tech's existing SaaS muscle suggests SaaS-first.
3. **Workflow rigidity.** Some platforms enforce one workflow (easier to build, harder to sell); others let each customer configure their own (harder to build, easier to sell).
4. **Pricing.** Per-seat? Per-matter? Per-portfolio? Hybrid? (e.g. base seat + per-letter-sent).
5. **Compliance depth.** Surface-level (record-keeping) vs. enforcement (block actions outside compliance windows). The latter is harder but a real differentiator.

### Acquisition lens

If R-Tech is built to sell, this product changes the acquisition picture:

- **Pure-play verification (Services 1+2):** acquirer is BankservAfrica, Mastercard, a TPPP, or a payments giant. Buy a mandate quality engine.
- **With workflow platform (Services 1+2+3):** acquirer could be a debt collection holding group (StratCol, IDC, MFC), a credit bureau (TransUnion, Experian), or a vertical SaaS PE house. Different valuation multiples — workflow ARR commands higher multiples than per-call utility revenue.

### Trigger conditions to un-park

Build this when ANY of:

- Service 1 + Service 2 combined ARR > R10M/year (proves the customer segment)
- 3+ existing customers explicitly asking for it (validates demand)
- Strategic acquisition by a debt collection group (then it's their platform problem to solve, not a build)
- Strong founder/operator hire from the collections industry (de-risks the domain knowledge gap)

### Notes

- Existing SA market players to study: Excalibur, Trace Africa, NuPay, Universal Software, Intec, Symbiosis, Webcollect. None are "AI-native" — that's the wedge.
- Adjacent regulatory developments worth monitoring: NCA amendments, DCA fee caps, AI in debt collection (PoPIA implications of automated decisioning).

---

*Last updated: when this was added.*
