# agent-dev-assistant

A multi-agent developer assistant powered by [Claude](https://claude.ai) and the [Model Context Protocol (MCP)](https://modelcontextprotocol.io). Given a task like *"review the auth module and suggest tests"*, the orchestrator plans which specialist agents to call, delegates to them, and synthesizes a final answer — all with full observability.

## Architecture

```mermaid
flowchart TD
    User([User Prompt]) --> Orch[Orchestrator\norchestrator.py]

    Orch -->|plan| Planner[Planning call\nClaude Sonnet]
    Planner -->|JSON step list| Orch

    Orch --> CR[code_reviewer\nsubagent]
    Orch --> DF[doc_finder\nsubagent]
    Orch --> TG[test_generator\nsubagent]

    CR -->|read_file| MCP[MCP Server\nmcp_server/server.py]
    DF -->|list_files\nread_file| MCP
    TG -->|read_file| MCP

    MCP -->|sandboxed I/O| FS[(Filesystem\nsandbox/)]
    MCP -->|git log| Git[(git)]

    CR --> Synth[Synthesizer\nClaude Sonnet]
    DF --> Synth
    TG --> Synth
    Synth --> Answer([Final Answer\n+ transcript log])
```

## How it works

The orchestrator makes a planning call to Claude to produce an ordered list of subagent steps. Each subagent is a focused Claude call with its own narrow system prompt and a restricted MCP toolset — `code_reviewer` can only `read_file`, `doc_finder` can `list_files` and `read_file`, and `test_generator` can only `read_file`. All file access flows through a sandboxed MCP server that enforces a path allowlist. Every call is logged with token counts, cache hit rates, latency, and cost estimate to a JSON transcript in `logs/`.

## Setup

```bash
# 1. Clone
git clone https://github.com/your-username/agent-dev-assistant
cd agent-dev-assistant

# 2. Install (Python 3.11+)
pip install uv
uv pip install -e ".[dev]"

# 3. Configure
cp .env.example .env
# Edit .env — set ANTHROPIC_API_KEY and MCP_SANDBOX_DIR

# 4. Put the code you want analysed in the sandbox
mkdir sandbox
cp -r path/to/your/project/* sandbox/

# 5. Run
python -m src.orchestrator "Review the auth module and suggest tests"
```

## Docker

```bash
# Build
docker build -t agent-dev-assistant .

# Run (mount your project as the sandbox)
docker run --rm \
  -e ANTHROPIC_API_KEY=your_key \
  -v $(pwd)/myproject:/app/sandbox \
  -v $(pwd)/logs:/app/logs \
  agent-dev-assistant \
  "Review the auth module and suggest tests"
```

## Example output

```
╭─────────────────────────────────────────────────╮
│ User Request                                    │
│ Review the auth module and suggest tests        │
╰─────────────────────────────────────────────────╯

Planning...
Orchestrator plan
├── doc_finder: Find documentation about the auth module in the codebase
├── code_reviewer: Review src/auth.py for bugs and security issues
└── test_generator: Generate pytest tests for src/auth.py

Running doc_finder...
    [doc_finder] -> list_files({"directory": ".", "pattern": "**/*.py"})
    [doc_finder] -> read_file({"path": "src/auth.py"})
  tokens in=1842 out=312 cache_hit=1124 (61%) latency=2.1s cost=$0.00412

Running code_reviewer...
    [code_reviewer] -> read_file({"path": "src/auth.py"})
  tokens in=987 out=428 cache_hit=987 (100%) latency=1.8s cost=$0.00201

Running test_generator...
    [test_generator] -> read_file({"path": "src/auth.py"})
  tokens in=1102 out=891 cache_hit=1102 (100%) latency=3.2s cost=$0.00318

Synthesizing final answer...

╭─────────────────────────────────────────────────╮
│ Final Answer                                    │
│ ## Code Review: src/auth.py                     │
│ **Severity: HIGH**                              │
│ ...                                             │
╰─────────────────────────────────────────────────╯

╭──────────────────────────────────────────────────────────────────╮
│ Observability                                                    │
│ Total: 3 subagents | in=3931 out=1631 | cache_hit=3213 (81.7%)  │
│ cost=$0.00931 | wall_time=9.4s                                   │
╰──────────────────────────────────────────────────────────────────╯
Transcript saved: logs/2026-05-25T21-30-00.json
```

## Design decisions

**Why subagents?** Three reasons: each subagent has a tighter system prompt tuned to its task (better outputs than one generic agent), each has a narrower MCP toolset (security boundary — the reviewer can't accidentally overwrite files), and the pattern is straightforward to parallelise. The tradeoff is additional API calls and orchestration complexity.

**Why MCP over plain function calling?** MCP is an open standard. The same `mcp_server/server.py` can be consumed by Claude Desktop, Cursor, or any other MCP-compatible client without changes. Plain function calling locks the tools into this one client implementation.

**Prompt caching** — subagent system prompts are marked `cache_control: ephemeral`. After the first call, subsequent calls to the same agent see 80-100% cache hit rates, cutting per-call input cost by ~90% for the cached portion.

**Biggest weakness** — the planning step adds one Claude round-trip before any real work starts. A production version should detect simple single-file requests and fast-path them directly to one subagent.

## Running tests

```bash
pytest tests/ -v
```

## License

MIT
