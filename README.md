# Skill Reviewer

Simple AI pull request reviews for GitHub Actions, Bitbucket Pipelines and GitLab CI/CD. Write your rules in one [SKILL.md](.reviewer/SKILL.md) and get one updated comment per pull or merge request.

## Try it locally

Run this from a checkout with Python 3.11 or newer. Preview needs no credentials, network or installation.

```sh
python3 -I reviewer.py --diff examples/refund.diff --preview
```

Look for `[1] +    if amount >= remaining:` in the output. The example skill says a customer can refund the entire remaining balance. The changed comparison rejects that case.

To get an actual review, set `REVIEW_API_KEY` in your environment and remove `--preview`. Model usage may cost money.

```sh
python3 -I reviewer.py --diff examples/refund.diff
```

Example of a finding (wording depends on the model)

> **Skill Reviewer**
>
> Added lines in diff: 1 · commit `local`
>
> - `refunds.py:2` — `A full refund now fails when amount equals remaining. Use > to allow equality.`

## Connect a repository

1. Commit [`.reviewer/SKILL.md`](.reviewer/SKILL.md) to the target branch. Replace the example refund rule with your own. The file is read as plain text, including any front matter. No scripts or linked files are loaded.
2. Store `REVIEW_API_KEY` as a CI secret. Choose one setup below and merge it into your CI configuration.
3. Open a same-repository request with a small text change. Look for **Skill Reviewer** in the discussion. A new push refreshes the summary. The reviewer never approves, merges or changes code.

| Platform | Setup | API access |
| --- | --- | --- |
| GitHub.com | Copy [github.yml](examples/github.yml) to `.github/workflows/review.yml`. No checkout required. | The action uses the built-in token with `contents: read` and `pull-requests: write`. |
| Bitbucket Cloud | Merge [bitbucket-pipelines.yml](examples/bitbucket-pipelines.yml) into `bitbucket-pipelines.yml`. Enable Pipelines. | Set secured `BITBUCKET_TOKEN` to a repository access token with repository read and pull request read/write. For a scoped API token also set `BITBUCKET_EMAIL` to the Atlassian account email. |
| GitLab.com | Add [gitlab-ci.yml](examples/gitlab-ci.yml) to `.gitlab-ci.yml`. | Set masked `GITLAB_TOKEN` to a project access token with API scope and permission to read the repository and create and edit its own MR notes. Use a dedicated bot. |

The examples pin the reviewer source by commit. For GitHub, set `with: {dry-run: 'true'}` on the action step to test without posting. For Bitbucket or GitLab, append `--dry-run` to the last command. Dry runs send the diff to the model and print the result to CI logs.

## Change the model or rules

| Setting | Default | Purpose |
| --- | --- | --- |
| `REVIEW_MODEL` | `gpt-4.1-mini` | Chat model with JSON object output |
| `REVIEW_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL, including any version prefix |
| `REVIEW_API_KEY` | unset | Key for that endpoint. Optional for local HTTP on loopback. |
| `--skill PATH` | `.reviewer/SKILL.md` | In GitHub Actions use the `skill` input. |

In CI the tool reads the skill at the target revision supplied by the platform. Locally it uses the file on disk. Try a different skill against the same patch with `python3 -I reviewer.py --skill my-rules.md --diff examples/refund.diff --preview`.

## What gets reviewed

The reviewer numbers added lines in the unified diff and sends the **full supplied patch and skill** in a single model request. The model returns line IDs. Python maps them to paths and line numbers, drops duplicates and keeps up to five findings. Unknown IDs and incomplete responses fail the run. The tool rechecks the revision before writing. There are no inline threads or background services.

- Only enable secret-bearing CI for trusted contributors. Branch authors can change CI scripts. Keep fork pipelines away from secrets and protect changes to review settings. The examples target same-repository changes.
- Use an endpoint approved for your code. Never put secrets in a skill or patch. Preview prints both. Treat reviews as suggestions and verify them before acting.
- The limit is 80,000 diff characters and 16,000 skill characters. Split larger changes. Host APIs may omit or truncate diffs. The model sees only the returned text and skips requests with no added lines.
- A missing skill, failed API call or changed commit stops publication. Check permissions, the target branch and the latest run. A previous report may remain visible, so check its commit.
- Reserve the **Skill Reviewer** heading for the bot. On Bitbucket use a dedicated account with permission to edit only its own comments. Concurrent first runs can create duplicate comments.

## Development

Python 3.11+ with no runtime dependencies. The CLI, diff parser and platform adapters live in [reviewer.py](reviewer.py). The tests use simulated provider responses and a loopback model server.

```sh
python3 -m unittest discover -s tests -v
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/skill-reviewer --diff examples/refund.diff --preview
```

[Report an issue](https://github.com/pvasylets/skill-reviewer/issues) with your platform, Python version and a minimal synthetic diff. Remove credentials and private code first.

## License

[MIT](LICENSE)
