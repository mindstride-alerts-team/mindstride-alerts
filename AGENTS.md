# `AGENTS.md` — Mindstride Alerts

## Project context

Mindstride Alerts is a hackathon project focused on tracking changes in patient health and notifying care providers.

The official project brief is the source of truth for functional requirements. Do not invent clinical or business rules.

## Task execution

- Execute one explicitly defined task at a time.
- Read the relevant project documentation before implementation.
- Verify prerequisites before starting.
- Modify only files required by the assigned task.
- Do not implement unrelated features.
- Ask for clarification when essential requirements are missing.
- Stop after completing the assigned task.

## Git workflow

- Keep `main` stable.
- Never implement changes directly on `main`.
- Use a dedicated branch named `feature/TXX-short-description` for each implementation task.
- Use `chore/short-description` for repository maintenance.
- Never commit, push, merge, or create a pull request without explicit human authorization.
- Never force push or rewrite shared Git history.
- Use Squash and merge for pull requests.
- Preserve pseudonymous Git identities and GitHub noreply email addresses.

## Collaboration

- Respect task ownership and file boundaries.
- Do not overwrite another contributor's changes.
- Do not revert unrelated modifications.
- Report dependency issues and potential merge conflicts.
- Do not introduce new dependencies or architectural changes without approval.

## Security and privacy

- Use synthetic patient data only.
- Never commit secrets, credentials, tokens, or personal information.
- Respect `.gitignore`.
- Do not access unrelated personal files.
- Do not expose contributor identities in source code, documentation, or logs.

## Clinical safety

- Do not invent clinical thresholds or medical recommendations.
- Distinguish observed data from inferred conclusions.
- Treat alerts as decision-support information, not medical diagnoses.
- Preserve human oversight.

## Code quality

- Prefer simple, maintainable, modular implementations.
- Avoid unnecessary abstractions and overengineering.
- Follow established project conventions.
- Handle errors explicitly.
- Keep documentation consistent with implementation.

## Testing

- Implement tests required by the assigned task.
- Run relevant tests before reporting completion.
- Verify all acceptance criteria.
- Never claim that unexecuted tests have passed.
- Report failures and unresolved issues.

## Final report

At the end of each task, report:

- Task completion status.
- Created and modified files.
- Implementation summary.
- Tests executed and results.
- Acceptance criteria status.
- Assumptions and decisions.
- Known limitations.
- Remaining blockers.

Do not start another task without explicit authorization.
