# frontend

Swarm's web UI: a static page (plain HTML, CSS and JS, no build step) that talks to the Swarm API (`server/`) over HTTP only. Nothing in the Python packages imports or serves these files.

```bash
# 1. the API (from the repo root, with the venv active)
swarm-api                                  # http://localhost:8765

# 2. the frontend, with any static server
python3 -m http.server 5173 -d frontend    # http://localhost:5173
```

The API allows requests only from `http://localhost:5173` by default. If you serve the frontend somewhere else, start the API with `--cors-origin <origin>`, and set `window.SWARM_API` in `config.js` if the API is not on `http://localhost:8765`.

| File | Purpose |
|------|---------|
| `index.html` | Layout: run history sidebar, new run form, run view |
| `app.js` | Loads agents and models, starts runs, streams transcripts (SSE), shows reports |
| `styles.css` | Styles, light and dark |
| `config.js` | API base URL |

Agents and their form fields come from `GET /api/agents`, which reads the registry (`agents/registry.py`). A new agent shows up here with no frontend change.
