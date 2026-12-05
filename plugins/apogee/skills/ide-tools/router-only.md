# Router-only IDE tools

Called through `execute_tool` (syntax in [SKILL.md](SKILL.md) §3). `*` = required parameter.
With a global IDE server, `execute_tool` itself also takes `projectPath`.

## Debugger

Use when a crash, hang or wrong value cannot be explained from logs and tests.
Typical flow: set breakpoints → start session → wait for pause → stack → frame values → stop.

| Tool | Parameters | Use |
|---|---|---|
| `xdebug_set_breakpoints` | `breakpoints*`: array of `{filePath, line, enabled, suspendPolicy, temporary, isLogMessage, isLogStack, isCaptureThreadDump}` (the last six are required in every item; read the error if a call fails) | Breakpoints or logpoints; no session needed |
| `xdebug_start_debugger_session` | `configurationName` or `filePath`+`line`, `programArguments`, `workingDirectory`, `envs`, `timeout` | Start under the debugger (a run point from `get_run_configurations`) |
| `xdebug_attach_to_process` | `pid*`, `debuggerKind` | Attach to an already running own process |
| `xdebug_get_debugger_status` | `sessionId` | Active and recent sessions |
| `xdebug_control_session` | `action*` (`STEP_INTO`, `STEP_OVER`, `STEP_OUT`, `RESUME`, `PAUSE`, `WAIT_FOR_PAUSE`, `STOP`; `DRAIN_EVENTS` is JVM-only), `sessionId`, `timeout` | Step, resume, stop |
| `xdebug_run_to_line` | `filePath*`, `line*`, `sessionId` | Run to a line without stepping |
| `xdebug_get_threads` | `sessionId`, `limit`, `offset` | Threads |
| `xdebug_get_stack` | `sessionId`, `threadId`, `limit`, `offset` | Call stack |
| `xdebug_get_frame_values` | `sessionId`, `frameIndex`, `depth` | Locals and arguments |
| `xdebug_get_value_by_path` | `path*` (array), `sessionId`, `frameIndex`, `depth` | Drill into a nested value |
| `xdebug_evaluate_expression` | `expression*`, `sessionId`, `frameIndex` | Evaluate in the frame |
| `xdebug_get_process_output` | `sessionId`, `startLine`, `maxLines` | stdout/stderr of the debuggee |
| `xdebug_list_breakpoints` | `filePath`, `sessionId` | Current breakpoints |
| `xdebug_remove_breakpoints` | `breakpoints*`: array of `{owner*, breakpointId?, filePath?, line?}`; `[{"owner":"agent"}]` removes all of yours | Clean up after yourself; never remove `owner: user` |
| `xdebug_set_breakpoints_muted` | `muted*`, `sessionId` | Mute all for a run |
| `xdebug_disassemble` | `sessionId`, `frameIndex`, `address`, `count` | Native code: which instruction faulted |
| `xdebug_get_registers` | `sessionId`, `frameIndex`, `registerNames` | Native machine state |
| `xdebug_read_memory` | `address*`, `count`, `width`, `sessionId` | Native code: bytes behind a pointer |
| `xdebug_set_data_breakpoint` | `expression` or `address`, `sizeBytes`, `accessType`, `sessionId` | Native watchpoint: who writes this value |
| `xdebug_list_data_breakpoints` | — | Watchpoints |
| `xdebug_remove_data_breakpoint` | `breakpointId` or `removeAll` (+`owner`) | Free a watchpoint slot (typically 4) |

Debugger support depends on the language plugin; if a session fails to start, report the
error and fall back to logs and tests.

## Database — local development only, read-only

| Tool | Parameters | Use |
|---|---|---|
| `list_database_connections` | — | First call: the `connectionId`. Use only local connections |
| `test_database_connection` | `id*` | Is the database up |
| `list_database_schemas` | `connectionId*` | Schemas; `isIntrospected=false` → introspect |
| `introspect_schema` | `connectionId*`, `databaseName*`, `schemaName*` | Load metadata |
| `list_schema_object_kinds` | `connectionId*` | Kind codes (`table`, `materialized-view`…) |
| `list_schema_objects` | `connectionId*`, `databaseName*`, `schemaName*`, `kind` | Tables, views, functions |
| `get_database_object_description` | `connectionId*`, `databaseName*`, `schemaName*`, `kind*`, `objectName*` | Columns, keys, indexes: check a migration |
| `execute_sql_query` | `connectionId*`, `databaseName*`, `schemaName*`, `queryText*` | `SELECT` only |
| `fetch_query_result` | `resultSetId*`, `offset*`, `pageSize` | Next page |
| `preview_table_data` | `connectionId*`, `databaseName*`, `schemaName*`, `tableName*`, `maxRowCount` | A few rows of test data |
| `list_recent_sql_queries` | `connectionId*` | Running queries |
| `cancel_sql_query` | `sessionId*` | Stop a stuck query you started |

## Coverage

| Tool | Parameters | Use |
|---|---|---|
| `coverage_run_configuration` | `configurationName` or `filePath`+`line`, `timeout` | Run tests with coverage → `runId` |
| `coverage_get_status` | `runId*` | Poll until loaded |
| `coverage_get_stats` | `runId*`, `filePaths`, `packageNames`, `classNames` | Totals per file or package |
| `coverage_get_file` | `runId*`, `filePath*` | Uncovered line ranges of one file |

Coverage needs a coverage driver for the language (for PHP: Xdebug or PCOV).

## Code search and project facts

| Tool | Parameters | Use |
|---|---|---|
| `search_structural` | `pattern*`, `fileType*` (`PHP`, `Java`, `Kotlin`…), `directoryToSearch`, `maxResults` | Search by code structure, e.g. `"new $C$()"` |
| `get_structural_patterns` | `category` | Ready-made patterns |
| `list_symfony_commands` | `fileGlob` | Console commands (Symfony) |
| `get_composer_dependencies` | `nameFilter` | Installed Composer packages and versions |
| `get_php_project_config` | — | PHP language level, interpreter, extensions |
| `get_file_problems` | `filePath*`, `errorsOnly` | One file (prefer direct `lint_files`) |
| `get_project_modules`, `get_project_dependencies`, `get_all_open_file_paths` | — | What the IDE sees; what the user has open |

## Symfony: Twig, forms, profiler (when the project uses them)

| Tool | Parameters | Use |
|---|---|---|
| `list_twig_template_usages` | `template`, `fileGlob` | Which controllers and templates render or include a template |
| `list_twig_template_variables` | `template`, `fileGlob` | Variables a template receives, with PHP types |
| `list_twig_components` | `search` | Symfony UX Twig components |
| `list_twig_extensions` | `search`, `includeFilters`, `includeFunctions`, `includeTests`, `includeTags` | Filters and functions available in templates |
| `list_symfony_forms` | — | Form types |
| `list_symfony_form_options` | `formType*` | Options of a form type |
| `list_symfony_profiler` | `url`, `route`, `controller`, `hash`, `limit` | Recent requests recorded by the profiler (dev only) |
| `get_symfony_profiler_details` | `hash*` (or `latest`), `collector`, `page` | One request: controller, queries, timings |
| `generate_symfony_service_definition` | `className*`, `format`, `useClassNameAsId` | Draft a service definition when autowiring is not used; paste it yourself with the edit tool |

## JVM (Java, Kotlin)

| Tool | Parameters | Use |
|---|---|---|
| `jvm_debug_set_exception_breakpoint` | `exceptionClass*`, `notifyCaught`, `notifyUncaught`, `condition` | Stop where an exception is thrown |
| `jvm_debug_set_method_breakpoint` | `classPattern*`, `methodName*`, `watchEntry`, `watchExit` | Stop on method entry or exit without a line |
| `jvm_debug_list_exception_breakpoints`, `jvm_debug_list_method_breakpoints` | — | Current JVM breakpoints |
| `jvm_debug_get_thread_dump` | `sessionId`, `count`, `interval` | Deadlocks and hangs |
| `jvm_debug_memory_class_snapshot` | `sessionId`, `baselineId`, `minDelta` | Instance counts; diff two snapshots for a leak |
| `jvm_debug_memory_get_instances` | `typeHandle*`, `limit` | Sample instances of a growing type |
| `jvm_debug_memory_read_fields` | `reads*` | Fields of those instances |
| `jvm_debug_memory_closest_gc_roots` | `objectHandles*` | Why an object is still alive |

## Custom inspections (Java, Kotlin)

For a project-specific check the built-in inspections lack. Develop in this order:
API → examples → PSI tree → compile → run on one file → run on the project.

| Tool | Parameters | Use |
|---|---|---|
| `generate_inspection_kts_api` | `language*` | API reference |
| `generate_inspection_kts_examples` | `language` | Example inspections |
| `generate_psi_tree` | `code*`, `language*` | Tree of a snippet, to write the matcher |
| `compile_inspection_kts` | `inspectionKtsCode*` | Compile only |
| `run_inspection_kts` | `inspectionKtsCode*`, `contextPath*`, `targetFileContent` | Run on one file |
| `run_inspection_kts_examples` | `inspectionKtsCode*`, `examples*` | Run on test cases |
| `run_inspection_kts_project` | `inspectionKtsCode*` | Run on every Java/Kotlin file |

## Only on the user's explicit request

These change state the user owns. Call them only when the user asked for exactly that.

| Tool | Parameters | Why it waits for a request |
|---|---|---|
| `reformat_file` | `files*`, `optimizeImports` | Uses the IDE's code style, which may differ from the project's formatter |
| `optimize_imports` | `files*` (array) | Also reorders imports by the IDE's style; unused imports are the project linter's job |
| `convert_java_to_kotlin` | `file_paths*`, `fix_external_usages` | Rewrites and renames files in place |
| `get_changelists`, `create_changelist`, `move_changes_to_changelist`, `set_active_changelist`, `delete_changelist` | — / `name*` / `files*`, `changeListName*` | The user's own grouping of uncommitted changes in the IDE |
| `air_set_session_title` | `title*` | Session metadata in the IDE's agent chat; harmless, but not the agent's to decide |
| `build_project` | `rebuild`, `filesToRebuild` | Builds through the IDE; the project's own build command is the gate |
| `xdebug_set_variable` | `path*`, `newValue*`, `sessionId`, `frameIndex` | Changes the debuggee's state, to test a hypothesis the user named |
| `open_file_in_editor` | `filePath*` | Moves the user's editor |

## Never

Not for agents, whatever the task. A server may still list them.

| Tools | Why |
|---|---|
| `read_file`, `search_file`, `search_text`, `search_regex`, `list_directory_tree`, `git_status`, `get_repositories` | Duplicate the agent's built-in tools and see only what the IDE indexes |
| `create_new_file`, `apply_patch` | Write files around the agent's checkpoints |
| `execute_terminal_command`, `invoke_ide_action`, `search_ide_actions` | Run commands or arbitrary IDE actions around the agent's restrictions |
| `create_database_connection`, `edit_database_connection` | Put credentials into the IDE's configuration |
| `import_data`, `inspect_import_file`, `inspect_import_query` | Write into a database |
| `export_query_result`, `list_data_extractors`, `execute_cross_db_query` | Copy data out of a database or across databases |
| `get_chrome_connect_cli`, `prepare_chrome_auto_connect` | Reach into the user's own browser profile |
