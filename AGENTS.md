# AGENTS.md

## Project purpose

DeOwning is an open-source commons management platform intended to support collective autonomy, mutual aid, ecological stewardship, and decentralized coordination.

The native seed bank is the first functional module.

## Engineering principles

- Maintainability over cleverness.
- Simplicity over premature abstraction.
- Explicit behavior over hidden behavior.
- Data integrity over convenience.
- Accessibility over visual novelty.
- Privacy by design.
- Open standards and data portability.
- Incremental development over wholesale rewrites.
- Community control over unnecessary vendor dependence.

## Before making changes

- Read relevant documentation.
- Inspect existing implementations.
- Check Git status.
- Understand applicable database constraints.
- Preserve existing working functionality.
- Respect unrelated user changes.

## Database rules

- Use migrations for schema changes.
- Preserve inventory event history.
- Use transactions for related writes.
- Enforce important invariants at the database level where practical.
- Never modify production data during testing.
- Never reset or delete a database without explicit approval.
- Treat geographic provenance and sensitive locations carefully.
- Avoid aggregating incompatible units.

## Implementation rules

- Keep business logic independent of HTTP handlers and frontend components.
- Validate input server-side.
- Enforce authorization server-side.
- Prefer conventional, understandable solutions.
- Document significant architectural decisions.
- Avoid unnecessary dependencies.
- Do not implement speculative future modules.

## Testing

- Add tests for new functionality.
- Run relevant existing tests.
- Include failure cases and permission boundaries.
- Report actual test results.
- Never conceal failures or claim unexecuted tests passed.

## Security

- Never commit secrets.
- Do not expose private or restricted geographic information.
- Minimize personal information collection.
- Avoid unauthorized production changes.
- Do not weaken security controls merely to make tests pass.

## Documentation

Assume future contributors may be volunteers with limited experience.

Explain why significant decisions were made, not merely what the code does.

Keep development, deployment, database, and architectural documentation synchronized with implementation.

## Completion reports

After each task, report:

- What changed.
- Files affected.
- Database migrations created.
- Tests executed and their results.
- Architectural decisions made.
- Known limitations and unresolved issues.
- Recommended next task.