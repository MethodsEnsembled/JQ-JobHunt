# JQ-JobHunt — Project Context for Claude

## What This Is

An agentic job application assistant. The core loop:
1. Read job search criteria from `config.yaml`
2. Query job boards, parse listings
3. Score/filter against user profile
4. Tailor resume for shortlisted roles
5. Present to user for approval before applying
6. Track application state

## Design Principles

- **Human-in-the-loop**: Never submit an application without explicit user approval
- **Transparency**: Show reasoning at each step (why a role was shortlisted, what was changed in the resume)
- **Config-driven**: All preferences live in `config.yaml`, not hardcoded
- **Modular**: Each core concern is a separate module with a clean interface

## Key Files

| File | Purpose |
|------|---------|
| `config.yaml` | Job search criteria, user profile path, preferences |
| `src/jq_jobhunt/config.py` | Load and validate config |
| `src/jq_jobhunt/job_search.py` | Query job boards, return structured listings |
| `src/jq_jobhunt/resume_tailor.py` | Modify base resume for a specific JD |
| `src/jq_jobhunt/application_manager.py` | Manage pipeline state, approval workflow |

## Tech Stack

TBD — tech stack research pending. Likely candidates:
- LLM calls: Anthropic Claude API (claude-sonnet-4-6 or haiku-4-5 for cost)
- Job board access: scraping or official APIs (LinkedIn, Indeed, etc.)
- Resume manipulation: python-docx or PDF generation
- State persistence: SQLite or simple JSON files
- CLI interface: Typer or Click

## Current Status

v0 skeleton. No dependencies installed yet. Build out modules one at a time.
