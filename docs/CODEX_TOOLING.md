# NEXUS Codex development tooling

Windows restoration on 2026-12-17 used Codex CLI 0.178.0 on Windows 11 build 26300, Windows PowerShell 5.1, Node.js 24.21.0, npm 11.19.0, Git for Windows 2.56.1 and Python 3.14.8. Git for Windows Bash 5.3.20 runs from the Git installation. The `bash` shim on `PATH` points to WindowsApps. The restored Codex commands and hooks use the native Windows runtimes.

The interactive account uses its default Codex home (`%USERPROFILE%\.codex` on Windows and `~/.codex` on Linux). The automation shell required a process-local `CODEX_HOME` because it runs under a separate sandbox account. Before installation, a user-only ACL backup outside Git captured `config.toml` and the existing execution rules. The backed-up configuration matched the original SHA-256. The restore added two marketplaces, three native plugin registrations and one user skill. The existing Ponytail marketplace was reused. Initial inspection found no repository Codex config, no user, repository or managed hook file, no standalone legacy ECC copy, and no explicitly configured CLI MCP server. The CLI also had the built-in `openai-curated` marketplace. ChatGPT's curated plugin cache is separate from the three native installs recorded here.

The configuration comparison found changes only under the marketplace and plugin sections. Codex appended two approved command-prefix rules for the public upstream verification and skill installation commands. Every original execution rule was preserved.

## Inventory

| Tool | Installed version and source | Installation method | NEXUS use |
| --- | --- | --- | --- |
| Ponytail | 5.4.0, [official `main` commit `c018488`](https://github.com/DietrichGebert/ponytail/tree/c01848810e995f356b91dfcf5d1d24fa8c5dda67) | Existing native marketplace, then `codex plugin add ponytail@ponytail` | `ponytail` for bounded changes and `ponytail-review` for simplicity review. |
| ECC | 2.2.3, [official tag `v2.2.3`](https://github.com/affaan-m/ECC/tree/v2.2.3), commit `c05b2d6` | Native marketplace pinned with `--ref v2.2.3`, then `codex plugin add ecc@ecc` | `postgres-patterns` for migrations and query design. `backend-patterns`, `coding-standards`, `security-review`, `tdd-workflow` and `verification-loop` for architecture, secure implementation and milestone gates. |
| Agent Skills | 0.6.18, [official tag `0.6.18`](https://github.com/addyosmani/agent-skills/tree/0.6.18), commit `e997ac5` | Native marketplace pinned with `--ref 0.6.18`, then `codex plugin add agent-skills@agent-skills` | `performance-optimization`, `constraint-driven-development`, `code-review-and-quality`, `test-driven-development` and `spec-driven-development`. |
| Anthropic Frontend Design | [Commit `c82f95b`](https://github.com/anthropics/skills/tree/c82f95bc9d46711013adb11f692bcd915f559ce0/skills/frontend-design) | Codex skill installer in the user skills directory | Interface work governed by `AGENTS.md` and `AL_SLOP.md`. Keep IBM Plex Mono, the approved palette and `#F7F7F4` canvas, compact native tables and controls, and minimal operational layouts. |
| Karpathy Guidelines | Source and revision pending | Await the Omarchy source URL or installation record | Planning and implementation guidance. The repository records prior use but omits distribution provenance. |

The Ponytail marketplace manifest selects upstream `main` even when the marketplace checkout is pinned. It installed the requested version number from `c018488`, which differs from the `v5.4.0` tag at `4b36f09`. The installed manifest, hooks and skills matched the reviewed `main` snapshot. Review the available commit and installed hook files again after future updates.

## Bundled hooks

All four command definitions require individual review in `/hooks`. `SessionStart` has two distinct handlers. No duplicate command was found in the inspected sources. Agent Skills ships Bash scripts for another harness that its native Codex plugin leaves unregistered. The standalone skill has no lifecycle commands.

| Plugin and event | Executed command and dependencies | File and network effects | Windows fixture duration |
| --- | --- | --- | --- |
| Ponytail `SessionStart` | `node -e` wrapper loads `hooks/ponytail-activate.js` via `CLAUDE_PLUGIN_ROOT`. It can run the repository mapper with Node and `git ls-files`. Matcher `startup\|resume\|clear\|compact`, 15 s timeout. | Reads project metadata and persists mode under `PLUGIN_DATA`. The mapper scans local files. No network call observed in reviewed paths. | 463–598 ms with `cmd.exe`, 981–1191 ms with PowerShell. |
| Ponytail `SubagentStart` | Same wrapper loads `hooks/ponytail-subagent.js`. Node built-ins and local plugin state, 15 s timeout. | Reads the active mode and emits context. No network call observed. | 188–201 ms with `cmd.exe`, 683–999 ms with PowerShell. |
| Ponytail `UserPromptSubmit` | Same wrapper loads `hooks/ponytail-mode-tracker.js`. Node built-ins and local plugin scripts, 15 s timeout. | Ordinary prompts were silent. Mode and band commands can change plugin or Claude-side state and start a local transcript importer. No network call observed in reviewed paths. | 196–210 ms with `cmd.exe`, 708–763 ms with PowerShell. |
| ECC `SessionStart` | `node -e` wrapper uses `PLUGIN_ROOT` and invokes `scripts/hooks/plugin-hook-bootstrap.js`, `session-start-bootstrap.js`, `run-with-flags.js` and `session-start.js`. Codex reported a 600 s timeout. Bootstrap subprocesses have 30 s limits. | Can read previous sessions and project context, register an observer lease and prune expired session metadata in the agent data area. The empty fixture wrote no file. No hook network call observed. | 913–1086 ms with `cmd.exe`, 1383–1511 ms with PowerShell. |

These ranges cover three direct synthetic runs per command and shell, including shell startup, in an isolated scratch directory. They are observations for dependency and overhead review. Ponytail adds process overhead to every prompt if its tracker is trusted. Use manual skill selection if that overhead is undesirable. Measure dispatch and startup again in a real session after making the trust decisions.

`codex plugin list --json` reported all three native plugins installed and enabled at the listed versions. The fresh local Codex app server discovered 26 Agent Skills, 328 ECC skills, seven Ponytail skills and seven standalone/system skills, including enabled `frontend-design`. Its ephemeral thread started in 149 ms after initialization, and `hooks/list` reported all four handlers enabled and untrusted with zero discovery errors or warnings. The successful local probe suppressed remote catalog traffic and ECC's MCP for that process. An earlier probe with remote access timed out. ECC's cache checker resolved all manifest references.

ECC also declares a separate `chrome-devtools` MCP server using `npx -y chrome-devtools-mcp@1.10.1`. It may download or launch a package when started. Treat it as a separate capability from ECC skills and hook trust. It was outside the hook fixtures.

## Reproduce and verify

Use the configured Codex home. Marketplace commands below are for a fresh home. Use the existing registration when `codex plugin marketplace list` already identifies the expected source.

```powershell
codex --version
codex plugin marketplace list
codex plugin marketplace add DietrichGebert/ponytail
codex plugin add ponytail@ponytail
codex plugin marketplace add affaan-m/ECC --ref v2.2.3
codex plugin add ecc@ecc
codex plugin marketplace add addyosmani/agent-skills --ref 0.6.18
codex plugin add agent-skills@agent-skills
codex plugin list --json
codex mcp list
node --version
npm.cmd --version
git --version
python --version
```

Use the shipped Codex `skill-installer` with `--repo anthropics/skills --ref c82f95bc9d46711013adb11f692bcd915f559ce0 --path skills/frontend-design`. To verify ECC's cached manifest on Windows, run the plugin's `scripts/codex/check-plugin-cache.js` using `node` with `CODEX_HOME` pointing to the same home as the plugin inventory. Codex CLI `/skills` shows skills and `/hooks` presents each handler for review. Review pending hooks in a fresh session, then check startup diagnostics and timing after any trust decisions. No ECC manual synchronization step is required. [Codex hook review](https://learn.chatgpt.com/docs/hooks)

For a later repository hook proposal, keep edit-time checks local and bounded. Inspect only changed files for redacted secret patterns and whitespace, use `git diff --check` at a checkpoint, and consider narrow guards for destructive commands and changes to `AGENTS.md` or `AL_SLOP.md`. A checkpoint or `Stop` status check can report missing verification evidence. Run full tests at milestone gates. These are proposals only.

Use one workflow where Ponytail, Karpathy, ECC and Agent Skills overlap. Select ECC PostgreSQL for schema and queries, ECC security for authorization, imports and credentials, Agent Skills performance for measurement, and Anthropic Frontend Design for interface changes. Use the relevant verification or review workflow before milestone completion. The V0.6 approval resumed application work while hook trust decisions remained pending.
