# Phase 2: Community coordination

The [organizer's proposal](reference/vision.md) is the requirements source, not a promise that every envisioned capability is in this release. The [paper form](reference/data%20form.png) remains the source for the seed-tracking workflow, not a profile or Divlab schema. The [traceability matrix](requirements-traceability.md) separates shipped work from the longer-term vision.

## Increment plan and decisions

1. Versioned migration adoption plus opt-in profiles. Keep usernames as stable keys, keep self-reported skills in Skill Share, and default profile fields to private. Store only volunteer-entered coarse areas; do not introduce address or coordinate fields.
2. Extensible categories and precise Divlab timing (implemented). Existing requests retain their day-based deadlines. Reuse category identifiers in later subscriptions. Stewards provision vocabulary in this increment; revisit who should hold that permission.
3. Explicit participant acceptance, decline, withdrawal, and completion (implemented). Invitations reserve space but are not consent. Willingness and legacy selection history are preserved. No automated assignment.
4. Targeted in-app notifications (implemented). Members explicitly follow categories, skills, broad service areas, or project activity, and can opt into request updates and Report Backs. Matching reasons are shown and deduplicated in PostgreSQL. No private profile data is used for matching.
5. Linked work (implemented): a new follow-up has one parent; a request can have multiple follow-ups. Links are durable, navigable in both directions and do not transfer status, deadlines, or participation.
6. Participant Report Backs (implemented): accepted and completed volunteers can contribute to closed requests, choose a signed-in audience, correct their own contribution or redact its text without changing operational history.
7. Lightweight projects (implemented): explicit owner-managed membership, updates, one-level replies, redaction, archival, opt-in notifications, and links to Divlab requests, seed lots and tools.

Flask/Jinja, PostgreSQL, and the existing single-group trust boundary remain in place. This is a development branch, not a release or authorization to deploy.

## Phase 2 review handoff

The seven Phase 2 increments are now represented in the development branch. Before a pilot release, review the [migration runbook](migrations.md), rehearse adoption and both hosting modes using synthetic data, and have organizers review the defaults below. Skill and area choices are explicit subscription topics, not qualification checks or distance calculations. Projects use one-level replies and instructions, links and alerts stay in the existing single-group application. Continuous tracking, automatic assignments, certifications, parcel authorization, payments, and external push remain outside Phase 2.

## Questions for organizer review

- Who should manage the category vocabulary and moderate categories with overlapping meanings?
- What granularity and audience are useful for shared operating areas, and how should profile and Report Back redaction requests be handled?
- Which project information is members-only versus visible to project participants? Who can invite participants or archive a project?
- What notification frequency is helpful, and which events should be bundled or deliberately omitted?
