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

## License

[MIT](LICENSE)
