@AGENTS.md

## Claude-specific notes

- The shared rules live in `AGENTS.md`. Put anything other agents also need there, not here.
- Shared permission rules are in `.claude/settings.json`. Commands that apply infrastructure or create secrets, force pushes and pushes to `main` are denied there on purpose; ask Vitor to run them. Branch and tag pushes are allowed per machine in `.claude/settings.local.json`.
