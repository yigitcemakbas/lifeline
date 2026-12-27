## What

## Why

## How tested
- [ ] `make check` passes
- [ ] Ran the gateway or the dashboard (`make run`) if they are affected

## Checklist
- [ ] PR title follows Conventional Commits (`feat(ai): ...`)
- [ ] Results updated if an exact experiment changed (`make reproduce-quick`)
- [ ] Docs updated (README, `docs/`, AGENTS.md, scenarios/README.md) where behaviour changed
- [ ] AI layer still produces no ranking, capacity or feasibility; optimizer still has no LLM calls
- [ ] No hazard-specific logic added under `lifeline/`
