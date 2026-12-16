# Review settings

Use GitHub Action inputs under `with`, CI variables in Bitbucket and GitLab, or CLI flags such as `--max-findings 5`. Local flags override environment variables. Set any limit in this table to `0` to disable that limit.

| Action input | CI variable | Default | Scope |
| --- | --- | --- | --- |
| `features` | `REVIEW_FEATURES` | `all` | Comma-separated feature names, `all` with exclusions, or `none` |
| `max-findings` | `REVIEW_MAX_FINDINGS` | `0` | Unique findings across the PR after verification |
| `max-diff-chars` | `REVIEW_MAX_DIFF_CHARS` | `80000` | Raw diff characters per part, or per PR without `split` |
| `max-skill-chars` | `REVIEW_MAX_SKILL_CHARS` | `16000` | Characters in the review instructions |
| `max-steps` | `REVIEW_MAX_STEPS` | `4` | Model-requested lookups per part |
| `max-tokens` | `REVIEW_MAX_TOKENS` | `0` | Input and output tokens across all model calls |
| `max-seconds` | `REVIEW_MAX_SECONDS` | `0` | Analysis time, including Git lookups |

The token budget uses a conservative byte estimate before each call and the model's reported usage afterwards. Insufficient budget, incomplete responses or invalid findings stop the review before publication. When the provider supplies an exact changed-file count, the reviewer stops if the diff contains fewer files. Provider limits, network timeouts and CI job timeouts still apply.

## Choose features

Use `all,-verify,-coverage` to skip verification and the file list. Use `split,verify,coverage` to keep those three features without any model-requested lookups.

| Feature | What it does |
| --- | --- |
| `list_files` | List tracked files, optionally under a path prefix |
| `read_file` | Read a file by path |
| `search_code` | Search for literal text across packages |
| `find_references` | Find whole-word matches for a name using Git |
| `read_tests` | Read or search files identified by test naming conventions |
| `get_diff` | Retrieve another file's patch from the supplied diff |
| `split` | Split by file, then by line for oversized files. A single line over the limit stops the run. |
| `verify` | Ask the same model to discard unsupported findings per part before publishing |
| `coverage` | List files with additions, skipped files and files used as context in the summary |

Enabled lookups are available on demand. They can overlap. For example, `read_file` can read test files even when `read_tests` is off. To restrict input to the diff and rules, keep command execution off and use `none` or enable only `split`, `verify` and `coverage`.

Repository lookups need Git with read access. CI fetches the PR commit into a temporary bare repository on the first such lookup. Local reviews read committed `HEAD` in the current Git repository. The reviewer skips symlinks, files over 1 MB and some common credential and dependency paths. These filters do not redact the diff or guarantee removal of secrets. Limit access to projects you can share with your model provider.

Each search returns up to 30 matches, up to three per file. Large file reads use 12,000-character windows. Long summaries may omit entries for space. The reviewer still attempts each selected inline comment.

## Run project commands

| GitHub input | CI variable | Local flag | Default |
| --- | --- | --- | --- |
| `run-commands` | `REVIEW_RUN_COMMANDS` | `--run-commands` / `--no-run-commands` | `false` |
| `command-image` | `REVIEW_COMMAND_IMAGE` | `--command-image` | `python:3.13-slim` |
| `command-timeout` | `REVIEW_COMMAND_TIMEOUT` | `--command-timeout` | 120 seconds per command, including startup (1–3600) |

CI reads `.reviewer/commands.txt` from the target commit and runs the commands against a Git archive of the PR commit. A PR cannot change the active list. Neither the model nor `SKILL.md` can request execution. Local `--diff` reviews use committed `HEAD` for both the list and the project. Make sure your diff matches that commit. `--preview` never runs commands. `--dry-run` runs enabled checks but skips posting.

Use up to eight lines of 1024 characters each. Blank lines and lines beginning with `#` are ignored. Each line runs under `/bin/sh -c` in its own container. Combine dependent steps with `&&` or put them in a project script. For an application, start it in a script, wait for a response on localhost, check the response and exit. A long-running server alone will time out.

Use a trusted Linux runner with the Docker CLI and daemon. GitHub-hosted Ubuntu runners include both. Bitbucket and GitLab require a runner that supports the Docker options below. If unavailable, checks stop with an error. There is no host fallback. Choose a trusted image with `sh`, `tar` and the dependencies preinstalled. Pin it by digest when possible.

The container runs as a non-root user with no external network, no host mounts, no CI credentials passed in and a read-only root filesystem. Temporary workspaces allow builds. Limits include 1 CPU, 1 GiB RAM and a 256 MiB Git archive. Only enable this for trusted CI workflows and code. PR code can read tracked files in the archive and files in the image. Keep secrets out of both, command text and logs.

Checks run once before analysis, even for a split diff. Each part receives the exit status and last 4000 bytes of combined output per command. A failed check or timeout is evidence for review and appears in the summary. It does not independently block a merge. Use a separate required CI check for that.
