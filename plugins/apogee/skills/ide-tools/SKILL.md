---
name: ide-tools
description: "Full catalog of a JetBrains IDE MCP server (any server with search_symbol, e.g. idea, rustrover, jetbrains_air_ide), for any language the IDE indexes: router-only tools through execute_tool (debugger, database, coverage, structural search, framework facts), call syntax, why a tool returns nothing, and which tools are never used. The everyday calls (callers, definitions, lint, rename) need no skill: RULES.md \"IDE\". Read before an IDE tool not named there, or when one fails or returns nothing."
---

# IDE tools over MCP

A running JetBrains IDE exposes its code model over MCP. It answers questions about
**meaning** — what a symbol is, who calls it, what a route maps to — that text search answers
only approximately. Use it for those; keep the built-in file, search, shell and git tools for
files, text and version control.

## 1. Find the server

The IDE can reach a session in two ways. Both serve the same tools from the same IDE:

| Server | Where it comes from | Scope |
|---|---|---|
| `jetbrains_air_ide` | Injected by the IDE's own agent chat (Air) into the session it launches; private to that session and authenticated by the IDE | Bound to the project the chat was opened in; its tools may have no `projectPath` parameter |
| A global entry, usually named after the IDE (e.g. `idea`) | The user's MCP config, pointing at the IDE's built-in MCP server; reachable from any session while the IDE runs | Serves every project open in the IDE: pass `projectPath` on every call |

A JetBrains server is recognised by its tools (`search_symbol`, `get_symbol_info`,
`execute_tool`), not by its name. When several are connected, use the first present:

1. `jetbrains_air_ide`;
2. a server from the user's config (`idea`, `rustrover`, …) whose IDE has this project open,
   with `projectPath` = the root of that project (file paths in arguments are relative to it).

Load a tool's schema with `ToolSearch` before its first call.

No JetBrains server in the session means the IDE is closed, or the server was configured after
the session started (servers connect only at session start). Say so once and continue with the
built-in tools. Never start the IDE or edit its configuration yourself.

## 2. Direct tools — use them without being asked

RULES.md "IDE" names when to call the first five; they need no skill loaded.

| Task | Tool | Notes |
|---|---|---|
| Where a function/type/class is defined | `search_symbol` | No hits in comments or strings, unlike grep |
| Signature, type, doc of a symbol at a position | `get_symbol_info` | Positions are 1-based. Use instead of opening the defining file |
| Who calls X / what X calls | `analyze_calls` (`INCOMING_CALLS` / `OUTGOING_CALLS`) | Before changing a public function. Find the FQN with `search_symbol` first |
| Rename a symbol everywhere | `rename_refactoring` | `preview=true` first, show the result, then apply. Never rename by text replace when this works |
| Lint files after an edit | `lint_files` | On every edited file, before the project's tests |
| Problems plus available fixes | `get_inspections` → `apply_quick_fix` | `apply_quick_fix` writes files: review the diff afterwards |
| Route → controller → file (Symfony) | `list_symfony_routes_url_controllers` | By route name, controller, partial path or full URL |
| Where a service is defined and wired (Symfony) | `locate_symfony_service` | Service id or class name |
| ORM entities and their fields (Doctrine) | `list_doctrine_entities`, `list_doctrine_entity_fields` | Check columns against the migrations |
| Run one test / run point | `get_run_configurations` → `execute_run_configuration` | A quick check; the project's own test command stays the gate |

Framework tools exist only when the IDE has the matching plugin; a missing tool is not an error.

## 3. Router-only tools — through `execute_tool`

The IDE can hide rarely used tools from the MCP list ("Router-only" mode in its MCP server
settings); they stay callable through `execute_tool`. Their catalog, parameters and use cases
are in [router-only.md](router-only.md); read it when the task is debugging (native or JVM),
a database, coverage, structural search, Twig/forms/profiler, a custom inspection, or
dependency or interpreter facts, and before calling any tool not named here.

Command syntax:

```
execute_tool  command: "<tool> --<param> <value> --<param> <value>"  [projectPath: "<root>"]
```

- Strings with spaces in double quotes: `--pattern "new $C$()"`.
- Arrays and objects as JSON literals: `--files ["a.rs","b.rs"]`.
- A missing or wrong parameter returns an error that names it
  (`No argument is passed for required parameter 'identifier'`): fix and retry once.
- There is no `help` or `list_tools`; the catalog is the only list. A tool the IDE has
  switched off answers `Tool '<name>' not found`.

## 4. Empty results are a finding, not an answer

The IDE answers only for what it indexes and understands. When a tool returns nothing (or
only a CSV header) where the code clearly has matches, look for one of these causes:

| Symptom | Usual cause |
|---|---|
| Nothing for a whole folder (symbols, routes, entities) | The folder is marked Excluded in the IDE project |
| No callers (`analyze_calls` "No callable symbol found"), no run points for files with tests, no dependencies | The build model is not attached (Cargo, Composer, Gradle, Maven project not linked) |
| A framework tool says the plugin is not enabled | The framework plugin is off for this project |
| Inspections flag valid modern syntax | The IDE's language level is older than the project's |
| Nothing for files under `worktrees/` or another linked worktree | The worktree is excluded from, or outside, the project the IDE opened; ask about the symbol in the main checkout's copy, or read the worktree's files directly |

Report the gap and its likely fix to the user once per session, fall back to the built-in
tools, and never conclude "there are none". Do not change the IDE's project files yourself.

## 5. Hard rules

- **Every tool has a class.** [router-only.md](router-only.md) ends with two lists: tools
  called only on the user's explicit request, and tools never called (file writes, shell
  commands, IDE actions, database writes and exports, the user's browser). Both hold even when
  the server lists the tool directly. Writes allowed without a request: `rename_refactoring`
  and `apply_quick_fix`, each followed by a diff review.
- **Git is the undo for IDE writes.** The IDE edits files outside the agent's own checkpoints,
  so rewind does not reach them. Before `rename_refactoring` or `apply_quick_fix`, have the
  files involved committed or otherwise clean; a bad result is reverted with git.
- **A tool in no list** (a newer IDE adds tools): read its description; read-only → use it like
  a router-only tool; anything that writes, runs or exports → ask the user first.
- **Databases: local development only, read-only.** Schema reads and `SELECT`; no DDL or DML
  (schema changes go through the project's migrations). Never export or copy rows that may
  hold personal data; never use a connection that points outside the local environment.
- **Debugger: the project's own processes only.** Stop every session you start and remove
  the breakpoints you set (`owner=agent`).
- The IDE never replaces the project's gates: its own build and tests still run after every
  change.
