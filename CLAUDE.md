@AGENTS.md

## Claude-specific notes

- The shared rules live in `AGENTS.md`. Put anything other agents also need there, not here.
- Shared permission rules are in `.claude/settings.json`. Commands that apply infrastructure, create secrets or push are denied there on purpose; ask Vitor to run them.
