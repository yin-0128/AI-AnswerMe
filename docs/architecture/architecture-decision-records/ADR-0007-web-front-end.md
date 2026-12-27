# ADR-0007: A React web front end with a local FastAPI backend

- **Status:** Accepted (owner, 2026-12-27), after trying a clickable mockup. Done the same day: the owner accepted the app and Streamlit was removed.
- **Replaces:** the "React/TypeScript frontend" row in [ADR-0001](ADR-0001-modular-monolith.md), which was rejected while Streamlit was enough.
- **Plan:** [web-frontend-plan.md](../../design/web-frontend-plan.md)

## Context

The student app is now a chat. Streamlit cannot open a slide by clicking its number in an answer, show actions only on hover, or give a proper side panel for slides. Its shutdown can also hang ([fix log](../../logs/fix-log.md), 2026-12-27). Checking slides is the main purpose of the app, so these limits matter.

ADR-0001 said to add an API when a client other than the Streamlit app needs one. A web front end is that client.

## Decision

1. **Front end:** React, TypeScript and Vite in `web/`, styled with plain CSS taken from the mockup.
2. **Backend:** a thin FastAPI layer in `src/ai_answerme/api/`. It also serves the built front end, so there is still one process, one address and one launcher.
3. **Still a modular monolith.** No accounts, database, queue or hosted service.
4. **Streamlit is removed** after the owner accepts the new app, not before.

## Alternatives

| Option | Why not |
|---|---|
| Polish Streamlit | Cannot do the slide panel and clickable numbers, which the owner values most |
| Custom CSS and HTML inside Streamlit | Breaks when Streamlit changes, and gives up the rule against custom HTML |
| Plain JavaScript without React | No build step, but editing, streaming and undo become hard to maintain by hand |
| Next.js | Needs a Node server at run time; this app needs only static files |
| Tailwind and shadcn/ui | More dependencies; the mockup's CSS already gives the look |

## Consequences

- A second language, and npm packages to keep up to date and audit.
- Node is needed to build the front end, but not to run it.
- A local web API can be reached by other websites open in the same browser unless it checks where requests come from. The plan covers this.
- **Revisit if** the app is to be shared with other students. That needs accounts, access control and permission to share the notes.
