# codegen-mcp

MCP server that lets Claude Code hand small jobs to a model behind `llm-gateway`.

| Tool | What it does |
|---|---|
| `generate_code(task, context_paths?, output_path?, model?)` | Writes a small function, or a new file such as unit tests. Reads `context_paths` itself and can write straight to `output_path`. |
| `ask_about_files(paths, question)` | Answers a question about long files. The server looks up the line number of every quote and flags quotes that aren't in the files. |

## File access

- Only inside the current project (`CLAUDE_PROJECT_DIR`). Off when the project is the home directory or above it.
- `.env`, keys, credential files and `.git` can't be read. This goes by file name, so a secret in an ordinary file is not caught.
- Files go only to `local-codegen`, never to a paid model.
- Writing creates new files only, and never in hidden folders.

## Setup

`llm-gateway` must be running.

```bash
cp .env.example .env   # set LITELLM_MASTER_KEY
uv sync
claude mcp add --scope user local-codegen -- uv run --directory ~/dev/home-infra/codegen-mcp server.py
```

`--directory` matters: without it, `uv run` looks for a project in whatever directory Claude Code was started from.

## Models

`local-codegen` is free and the default. `gpt-codegen`, `cloud-default` and `cloud-strong` are paid. To add one, define it in `llm-gateway/config/litellm.yaml` and add it to `Model` in `server.py`.

## Tests

`uv run pytest`

## License

MIT
