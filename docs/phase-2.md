# Phase 2: Community coordination

The [organizer's proposal](reference/vision.md) is the requirements source, not a promise that every envisioned capability is in this release. The [paper form](reference/data%20form.png) remains the source for the seed-tracking workflow, not a profile or Divlab schema. The [traceability matrix](requirements-traceability.md) separates shipped work from the longer-term vision.

## Increment plan and decisions

1. Versioned migration adoption plus opt-in profiles. Keep usernames as stable keys, keep self-reported skills in Skill Share, and default profile fields to private. Store only volunteer-entered coarse areas; do not introduce address or coordinate fields.
2. Extensible categories and precise Divlab timing; preserve existing requests and their day-based deadlines. Reuse category identifiers in later subscriptions.
3. Explicit participant acceptance, decline, withdrawal, and completion; preserve willingness and history of legacy selections. No automated assignment.
4. Targeted in-app notifications, with opt-in rules, an explanation, and database-backed idempotency. Keep matching separate from sending.
5. Linked work with independent status and durable, navigable relationships.
6. Participant Report Backs: distinguish auditable operational history from redactable narrative.
7. Lightweight projects, membership, and threads, building on the Divlab link model and notification rules.

Flask/Jinja, PostgreSQL, and the existing single-group trust boundary remain in place. This is a development branch, not a release or authorization to deploy.

## Questions for organizer review

- Who should manage the category vocabulary and moderate categories with overlapping meanings?
- What granularity and audience are useful for shared operating areas, and how should profile and Report Back redaction requests be handled?
- Which project information is members-only versus visible to project participants? Who can invite participants or archive a project?
- What notification frequency is helpful, and which events should be bundled or deliberately omitted?
