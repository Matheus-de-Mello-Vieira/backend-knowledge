# Backend Knowledge

A personal, Obsidian-compatible knowledge base for backend engineering, systems fundamentals, and applied AI engineering. The project combines interconnected technical notes with a modular agentic AI system for researching, organizing, reviewing, and maintaining them.

The goal is twofold: to understand backend technologies beyond their public interfaces and to explore how software engineering principles can make AI-assisted workflows more reliable, controllable, and maintainable.

## Knowledge base

The notes connect foundational mechanisms to concrete implementations and engineering trade-offs.

| Domain | Topics |
| --- | --- |
| [Operating systems](Operating%20Systems/) | Processes, scheduling, memory management, IPC, sockets, storage, and containerization |
| [Networking](Networking/) | Protocols, connections, and network infrastructure |
| [Backend engineering](Backend%20Engineering/) | Communication patterns, concurrency, distributed operations, observability, and performance troubleshooting |
| [Databases](Databases/) and [caching](Cache/) | Transactions, isolation, consistency, database internals, PostgreSQL, Redis, and caching strategies |
| [Technologies](Technologies/) | Go, Python, Node.js, TypeScript, NGINX, and their implementation details |
| [Web APIs](Web%20APIs/) and [security](Security/) | API design, authentication, authorization, threat modeling, and data protection |
| [AI engineering](AI%20Engineering/) | LLMs, context engineering, agents, retrieval, RAG, MCP, and spec-driven development |

Open the repository as an Obsidian vault or browse the Markdown files directly on GitHub. Numbered notes suggest a learning sequence; links connect related concepts across abstraction levels.

## Agentic AI architecture

Maintaining a growing, interconnected knowledge base involves more than generating text. New material must be retrieved, compared with existing knowledge, assigned to the appropriate location, integrated without unnecessary duplication, and validated before publication.

To address this, the repository includes a custom [Codex skill system](.codex/skills/README.md) built around composable workflows, specialized capabilities, explicit contracts, and deterministic tooling.

```mermaid
flowchart TD
    A[User request] --> B[Intent-based workflow routing]
    B --> C[Read-only workflows]
    B --> D[Authorized mutation workflows]
    C --> E[Retrieval and semantic analysis]
    E --> F[Answer or review findings]
    D --> J[Retrieval and semantic planning]
    J --> G[Writing and structural changes]
    G --> H[Linting and link validation]
    H --> I[Updated knowledge base]
```

### Engineering principles

- **Separation of concerns:** retrieval, placement, boundary analysis, writing, review, and mechanical validation have distinct responsibilities and contracts.
- **Progressive disclosure:** load only the skills and references required by the current workflow and decision gate.
- **Retrieval-grounded reasoning:** use lexical and semantic retrieval, query expansion through HyDE, and source inspection before making knowledge-management decisions.
- **Controlled execution:** distinguish read-only operations from authorized mutations and restrict delegated agents to explicitly assigned responsibilities.
- **Hybrid validation:** combine semantic AI review with deterministic Python checks for mechanically verifiable invariants.
- **Maintainability:** define canonical policy ownership, dependency direction, and change-impact procedures to prevent duplicated or contradictory instructions.

### Representative workflows and capabilities

| Component | Responsibility |
| --- | --- |
| [Note Workflow](.codex/skills/note-workflow/SKILL.md) | Route user intent to the appropriate workflow without loading unrelated instructions. |
| [Note Topic Search](.codex/skills/note-topic-search/SKILL.md) | Retrieve and verify existing knowledge through QMD, with filesystem search as a fallback. |
| [Note Ingestion](.codex/skills/note-ingestion/SKILL.md) | Incorporate supplied material into the existing knowledge architecture. |
| [Note Home Finder](.codex/skills/note-home-finder/SKILL.md) | Determine the appropriate canonical location for knowledge. |
| [Note Review](.codex/skills/note-review/SKILL.md) | Assess note quality and structure without modifying the repository. |
| [Markdown Consolidator](.codex/skills/markdown-consolidator/SKILL.md) | Orchestrate multi-source evidence extraction, reconciliation, review, and publication. |

## Case study: multi-agent Markdown consolidation

The [Markdown Consolidator](.codex/skills/markdown-consolidator/) addresses the problem of combining overlapping or conflicting sources without silently losing relevant information. Unlike ordinary single-source ingestion, it defines a staged orchestration protocol with explicit evidence accounting and independent review.

```mermaid
flowchart TD
    A[Source inventory] --> B[Evidence extraction and topic organization]
    B --> C[Comparison and conflict resolution]
    C --> D[Integration planning when required]
    D --> E[Candidate publication]
    E --> F[Review and validation]
    F --> G{Quality gates pass?}
    G -->|No| H[Bounded repair and re-review]
    H --> F
    G -->|Yes| I[Publish accepted revision]
```

Each semantic stage follows a specify, produce, reconcile, review, and validate cycle before dependent work advances. Immutable task specifications and receipts track scope and attempts; bounded concurrency and retry rules control execution. Deterministic validators check invariants such as evidence coverage, accepted attempts, review coverage, integration plans, and local links. Semantic reviewers assess meaning and writing quality where structural checks alone are insufficient.

Explore the implementation:

- [Execution protocol](.codex/skills/markdown-consolidator/references/execution-protocol.md) and [artifact contracts](.codex/skills/markdown-consolidator/references/contracts.md)
- [Independent review protocol](.codex/skills/markdown-consolidator/references/review-protocol.md) and [quality gates](.codex/skills/markdown-consolidator/references/quality-gates.md)
- [Python validators and orchestration utilities](.codex/skills/markdown-consolidator/scripts/)
- [Smoke tests](.codex/skills/markdown-consolidator/tests/)

## Tooling and verification

| Component | Purpose |
| --- | --- |
| Obsidian and Markdown | Durable, interconnected technical knowledge |
| OpenAI Codex | Agent execution, reusable skills, and orchestration |
| QMD via MCP | Lexical and semantic retrieval over repository notes |
| Python and uv | Deterministic validation, link processing, and automation |
| Markdownlint | Markdown formatting and lint validation |
| [Codex hooks](.codex/hooks/) | Python environment checks and active Obsidian note context |

With Python 3.13+ and `uv` available, run the following checks from the repository root:

```bash
uv run .codex/skills/markdown-consolidator/tests/smoke_test.py
uv run .codex/skills/markdown-link-normalizer/tests/test_links.py
```

Agent workflows require a compatible Codex environment; QMD retrieval also requires a configured and indexed collection. The smoke and regression tests exercise deterministic tooling, not end-to-end LLM accuracy.

## Architecture and maintenance

- [Repository conventions](AGENTS.md): knowledge organization, conceptual ownership, writing, and linking.
- [Skill system architecture](.codex/skills/README.md): workflows, capability boundaries, and progressive disclosure.
- [Skill maintenance policy](.codex/skills/MAINTENANCE.md): contract ownership, dependency management, and change-impact analysis.
- [Codex configuration](.codex/config.toml): MCP integration and execution hooks.

This is an evolving personal study and engineering project, not a deployed backend service or a production AI platform. Its automation is a practical environment for experimenting with retrieval, agent orchestration, context management, and reliability-oriented workflow design.
