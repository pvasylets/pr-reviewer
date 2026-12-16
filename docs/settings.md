# Review settings

Use GitHub Action inputs under `with`, CI variables in Bitbucket and GitLab, or CLI flags such as `--max-findings 5`. Local flags override environment variables. Set any numeric option to `0` to disable that limit.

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

Enabled lookups are available on demand. They can overlap. For example, `read_file` can read test files even when `read_tests` is off. To restrict input to the diff and rules, use `none` or enable only `split`, `verify` and `coverage`.

Repository lookups need Git with read access. CI fetches the PR commit into a temporary bare repository on the first such lookup. Local reviews read committed `HEAD` in the current Git repository. The reviewer skips symlinks, files over 1 MB and some common credential and dependency paths. These filters do not redact the diff or guarantee removal of secrets. Limit access to projects you can share with your model provider.

Each search returns up to 30 matches, up to three per file. Large file reads use 12,000-character windows. Long summaries may omit entries for space. The reviewer still attempts each selected inline comment.
