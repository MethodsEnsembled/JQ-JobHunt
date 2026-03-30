# JQ-JobHunt

JQ-JobHunt is an agentic job application assistant that searches job boards for matching roles, parses requirements, tailors resumes, and manages the application process with human-in-the-loop approval.

## Overview

JQ-JobHunt automates the tedious parts of job searching while keeping you in control of the decisions that matter:

1. **Job Search** — Queries job boards (LinkedIn, Indeed, etc.) based on your criteria
2. **Requirement Parsing** — Extracts and scores role requirements against your profile
3. **Resume Tailoring** — Adapts your base resume to highlight relevant experience per role
4. **Application Management** — Tracks pipeline state and surfaces decisions for human approval

## Project Structure

```
src/jq_jobhunt/
├── job_search.py        # Job board querying and result parsing
├── resume_tailor.py     # Resume customization per job description
├── application_manager.py  # Pipeline state and approval workflow
└── config.py            # Configuration loading and validation
config.yaml              # Job search criteria and preferences
```

## Setup

```bash
# Create and activate virtualenv
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows

# Install dependencies (TBD after tech stack finalization)
pip install -e .
```

## Configuration

Edit `config.yaml` to set your job search criteria, target roles, and preferences before running.

## Status

v0 — skeleton. Tech stack and dependencies TBD.
