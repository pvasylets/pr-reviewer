# PR Reviewer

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

## One file for multiple repositories

Use a path or paste a file link from GitHub, Bitbucket or GitLab. The rules can live on a different platform from the code. A branch link picks up future edits. A commit link pins the rules.

```yaml
# GitHub Actions
with:
  skill: https://github.com/your-team/rules/blob/main/SKILL.md
```

For Bitbucket and GitLab, set the CI variable `REVIEW_SKILL` to the same path or URL. For private links, supply a read-only `SKILL_TOKEN` for the rules repository. Bitbucket API tokens also need `SKILL_BITBUCKET_EMAIL`. Keep credentials out of URLs.

## Try it locally

With Python 3.11+ and no dependencies, preview the exact model input offline.

```sh
python3 -I reviewer.py --diff examples/refund.diff --preview
```

The example changes `>` to `>=`, blocking a full refund. Remove `--preview` and set `REVIEW_API_KEY` for a live review. Use `--skill` for a different file or link.

## Scope

- Only run secret-bearing CI on trusted branches. The reviewer sends the supplied diff and skill text to the model. Usage may incur charges.
- Up to five findings per run. Identical comments on the same line are skipped. The summary keeps all findings if a platform rejects a line comment. No automatic approvals or merges.
- One text file, up to 16,000 characters, and one diff, up to 80,000 characters. Larger inputs stop the run. Providers may truncate diffs.

[MIT](LICENSE) · [Tests](tests) · `python3 -m unittest discover -s tests`
