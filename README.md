# PR Reviewer
Example - https://github.com/pvasylets/pr-reviewer/pull/2
Simple AI code reviews for GitHub Actions, Bitbucket Pipelines and GitLab CI. Give it a `SKILL.md` file with your review rules. When a pull or merge request opens or changes, it comments on added lines and updates one summary.

## Setup

1. Add `REVIEW_API_KEY` to your CI secrets. The default model is `gpt-6.2-sol`.
2. Copy the example for your platform and set the permissions below.
3. Put your rules in [`.reviewer/SKILL.md`](.reviewer/SKILL.md) on the target branch or use a shared file link.

| Platform | Configuration | Access |
| --- | --- | --- |
| GitHub.com | Copy [github.yml](examples/github.yml) to `.github/workflows/review.yml` | Built-in token with contents read and pull requests write |
| Bitbucket Cloud | Merge [bitbucket-pipelines.yml](examples/bitbucket-pipelines.yml) into your pipeline | `BITBUCKET_TOKEN` with repository read and pull request read/write. For an API token, add `BITBUCKET_EMAIL`. |
| GitLab.com | Add [gitlab-ci.yml](examples/gitlab-ci.yml) to `.gitlab-ci.yml` | `GITLAB_TOKEN` with API access to read the project and post MR discussions |

## Review settings

By default, the reviewer can look up related code and tests in the PR commit. It splits large diffs, rechecks proposed findings and lists reviewed files in the summary. Running project code requires a separate opt-in.

For a **diff-only review**, add this to the GitHub Actions step. Keep any existing inputs under the same `with` key.

```yaml
with:
  features: none
```

In Bitbucket Pipelines or GitLab CI, set `REVIEW_FEATURES=none`. Locally, use `--features none`.

| `features` | Behavior |
| --- | --- |
| `all` (default) | Enable all features |
| `all,-verify` | Disable the second review of findings |
| `split,verify` | Split large diffs and recheck findings without reading other files |
| `none` | One pass on the supplied diff and your rules, with no repository lookups |

Choose any combination of `list_files`, `read_file`, `search_code`, `find_references`, `read_tests`, `get_diff`, `split`, `verify` and `coverage`.

**No finding limit by default.** Set `max-findings: 5` for up to five findings across the entire PR. `max-diff-chars` defaults to `80000` per part. Without `split`, a larger diff stops the review. Set a limit to `0` to remove it. See [all settings and budgets](docs/settings.md).

## Run project commands (optional)

Commit `.reviewer/commands.txt` on the target branch. Put one command per line.

```text
python -m unittest discover -s tests
python scripts/smoke.py
```

Enable the checks in the GitHub Actions step.

```yaml
with:
  run-commands: true
```

For Bitbucket or GitLab set `REVIEW_RUN_COMMANDS=true`. Leave it off or use `false` to disable execution, even with `features: all`.

Each command runs once in a fresh Linux Docker container without external network access. The model sees exit codes and short log excerpts. The summary shows command statuses. [Docker setup, images and application checks](docs/settings.md#run-project-commands).

## One file for multiple repositories

Use a path or paste a file link from GitHub, Bitbucket or GitLab. The rules can live on a different platform from the code. A branch link picks up future edits. A commit link pins the rules.

```yaml
# GitHub Actions
with:
  skill: https://github.com/your-team/rules/blob/main/SKILL.md
```

For Bitbucket and GitLab, set the CI variable `REVIEW_SKILL` to the same path or URL. For private links, supply a read-only `SKILL_TOKEN` for the rules repository. Bitbucket API tokens also need `SKILL_BITBUCKET_EMAIL`. Keep credentials out of URLs.

## Try it locally

With Python 3.11+, preview the initial model requests offline.

```sh
python3 -I reviewer.py --diff examples/refund.diff --preview
```

The example changes `>` to `>=`, blocking a full refund. Remove `--preview` and set `REVIEW_API_KEY` for a live review. Use `--skill` for a different file or link.

## Scope

- Run only on trusted branches. The model receives your rules, the diff, any requested repository excerpts and enabled check results. Additional requests can increase cost.
- Comments target added lines. Identical comments on the same line are skipped. The reviewer never approves or merges a PR.
- Coverage describes the diff returned by your provider. Providers may truncate diffs. Model context and CI time limits still apply.

[MIT](LICENSE) · [Tests](tests) · `python3 -m unittest discover -s tests`
