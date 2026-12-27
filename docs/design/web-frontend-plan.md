# Web front end plan (2026-12-27)

> **Status:** plan and packages approved by the owner 2026-12-27, who also asked for a production-ready look. All five steps done the same day. Decision record: [ADR-0007](../architecture/architecture-decision-records/ADR-0007-web-front-end.md). The design is the clickable mockup the owner tried on 2026-12-27 (`reports/mockups/modern-chat.html`, private).

## 1. Goal and scope

Replace the Streamlit page with a web page that looks and works like the mockup, using the real search and answers.

**The new app does everything the current one does:**

- Saved chats: create, reopen, rename, delete. The chats already saved open unchanged.
- Questions: ask, edit, delete, stop, try again.
- Subject, background, earlier parts, figure details and marks.
- Sources, how it was answered, ratings with a note, light and dark, close app.

**New:**

- Clicking a number in an answer opens that slide's text in a side panel.
- Chats are searchable by name and grouped by date.
- Edit and Delete appear when the mouse is over a question. On touch screens they are always visible.
- Undo after deleting a chat or question.
- A phone-width layout, on this computer only.

**Not included:**

- Changes to models, prompts, search or the default config. The reported 52% must still apply.
- Memory between questions. It needs its own plan and measurement.
- Slide pictures. The panel shows the slide's text, as now.
- Accounts, sharing, or opening the app from another device.

## 2. How it fits together

```text
Browser (web/, React)
   |  http://127.0.0.1:8501, same address as now
   v
src/ai_answerme/api/          checks requests, streams answers, serves the page
   v
src/ai_answerme/application/  chat service (moved out of the Streamlit file) + existing answering code
   v
existing search, generation, chat files and traces (unchanged)
```

- **One process.** The backend serves the built page, so there is no second server to start.
- **Chat rules move once.** Asking, editing, retrying and deleting now live in `streamlit_app.py`. They move to `application/chat_service.py`, with tests, so the API stays thin.
- **Display rules stay in Python.** `presenter.py` still removes links and images and prepares source names. The page only draws what it receives.
- **One answer at a time.** The graphics card holds one answer model, so a second question while one is running gets a clear "busy" message.

### API

| Request | Purpose |
|---|---|
| `GET /api/info` | Subjects, examples, config version, whether ratings are on |
| `GET /api/chats` | Chat names and dates |
| `GET /api/chats/{id}` | One chat with its questions and answers |
| `PATCH /api/chats/{id}` | Rename |
| `DELETE /api/chats/{id}` | Delete |
| `POST /api/questions` | Ask in a new or existing chat; streams the answer |
| `PUT /api/chats/{id}/questions/{qid}` | Edit and answer again; streams |
| `POST /api/chats/{id}/questions/{qid}/retry` | Try again; streams |
| `DELETE /api/chats/{id}/questions/{qid}` | Delete one question |
| `PUT /api/chats/{id}/questions/{qid}/rating` | Thumbs up or down, with a note |
| `POST /api/stop` | Stop the running answer |
| `POST /api/close` | Close the app |

- **Streaming:** the answer arrives as small events: `searching`, `working` (seconds only, never the reasoning), `text`, then `done` with the checked answer, or `error` with a plain message.
- **Stop:** the backend ends the model request at its next piece of output, so the graphics card is freed. During the short search step it can take a few seconds, as now.
- **Undo:** the page waits about 6 seconds before it sends the delete. If the page is closed in that time, nothing is deleted.
- **Close:** the backend sets a time limit on shutdown, which fixes the hang found on 2026-12-27.

## 3. New dependencies (need approval)

| Where | Package | Why |
|---|---|---|
| Python | `fastapi`, `uvicorn` | The backend. Uvicorn is already installed through Streamlit. |
| Python, tests only | `httpx` | Testing the API. Already installed. |
| Page | `react`, `react-dom` | The page itself |
| Page | `react-markdown`, `remark-gfm` | Shows formatted answers and tables without allowing raw HTML |
| Page | `remark-math`, `rehype-katex`, `katex` | Formulas. 89 of 1,636 distinct stored answers contain some. |
| Build and tests only | `vite`, `@vitejs/plugin-react`, `typescript`, `vitest`, `@testing-library/react`, `jsdom` | Building and testing the page |

- All are free and run on this computer. Versions are pinned (`constraints.txt`, `package-lock.json`).
- Node 22 is already installed. The built page (`web/dist/`) is not committed; the launcher builds it when it is missing or older than the source.
- `streamlit` is removed at the end.

## 4. Safety

The rules of the [threat model](../security/threat-model.md) stay. A web API adds one new risk, marked new.

| Risk | Protection |
|---|---|
| **New:** another website open in the browser sends requests to the local app, to read or delete chats | Accept only requests addressed to `127.0.0.1:8501` or `localhost:8501`, and refuse any that come from another site. No cross-site access is enabled. |
| Slide text makes the model write a link or picture that leaks data (T13) | Python still removes them. In addition, the page's security policy lets the browser load only from the app itself. |
| Text from notes or questions runs as code | Everything is drawn as text or safe Markdown. Raw HTML is never inserted. |
| Reachable from the network (T12) | Listens on `127.0.0.1` only |
| Unsafe chat IDs or very large input | IDs are checked as now; the 4,000-character limit and a request size limit are enforced in the backend |
| Private data in Git | `data/chats/`, `data/traces/` and `web/dist/` are ignored; test data is invented |
| Vulnerable packages (T10) | `npm audit` for run-time packages joins `pip-audit` in CI and blocks |

## 5. Steps

| Step | Work | Done when |
|---|---|---|
| 1. Backend | Chat service, API, streaming, stop, close, request checks | API tests pass with a fake model; the model requests and answers of the default config are identical to before |
| 2. Page | Turn the mockup into React components and connect them to the API | Every action in §1 works against the backend; page tests pass |
| 3. Launcher and CI | Launcher builds and starts the new app; CI also type-checks, tests and builds the page | CI passes; a double-click opens the new app |
| 4. Live check | Real browser and real model: all actions, light, dark, phone width, formulas, code, a long answer, Ollama turned off | No open faults |
| **Owner tries it** | Runs beside the old app, on port 8502 | Owner accepts, or lists changes |
| 5. Switch | Move to port 8501, remove Streamlit and its tests, update README, setup guide, architecture and threat model | All checks pass and no Streamlit reference is left |

Steps 1 to 4 run without stopping, and the work is committed only after approval. The only planned stop is for the owner to try the app before Streamlit is removed.

**Time:** steps 1 to 4 should take Claude about an hour, mostly installing, testing and live checks. No long model runs are needed.

## 6. Acceptance criteria

1. Every action in §1 works in the browser with the real model.
2. Chats saved by the Streamlit version open with their answers, sources and ratings.
3. The default config sends the model the same requests and gives the same answers as before.
4. Clicking a number always opens the slide it cites.
5. The reasoning text never reaches the browser, and errors contain no internal addresses.
6. Requests from another site are refused, shown by a test.
7. Stop frees the model, and Close app ends the program within 5 seconds, even in the middle of an answer.
8. The page works with a keyboard only and at 400 px width, in light and dark.

## 7. Risks

| Risk | What we do |
|---|---|
| Two languages to maintain | Few packages, one CSS file, no state library; Python keeps the rules |
| Something the old app did gets lost | The current app tests are used as a checklist; Streamlit stays until the owner accepts |
| Formulas or code look wrong while an answer is still arriving | Unfinished formulas are shown as plain text until complete; checked in step 4 |
| The new page makes answers look more trustworthy than they are | The reminder to check slides and calculations stays; "not enough in the notes" stays clearly marked |

If the new app is not accepted, Streamlit is still there and `web/` and `api/` can be deleted. The saved chats keep the same format, so nothing is lost either way.

## 8. Needs the owner's decision

1. The packages in §3.
2. Removing Streamlit after acceptance (step 5).
