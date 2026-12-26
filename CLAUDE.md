# git-law

Turns the history of a law into a git repository. [README.md](README.md) explains
the format; keep it current when the format or the publisher changes.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest
.venv/bin/python -m gitlaw.build laws/<name> out/<name>   # local, safe
.venv/bin/python -m gitlaw.publish --dry-run laws/<name>  # what publish would change
.venv/bin/python -m gitlaw.publish laws/<name>            # writes to GitHub
```

Publish only when asked. Data merged here reaches the generated repository only then.
Never edit a generated repository: fix the data here.

### After publishing a new repository

- Add the repository to the scheduled tasks that run `law-update` and `law-verify`, in
  [claude.ai/code/routines](https://claude.ai/code/routines). Otherwise they cannot do the
  dry run of that law.
- Remind the user to turn off "Allow comments on individual commits" by hand, in the settings of
  the repository, under Commits. GitHub has no known API for it, and otherwise outsiders can
  comment.

## The metaphor

When in doubt, do what git would do.

- A pull request is the proposal: its description says what it changes and why.
- A review is a comment, one for each vote or decision. Results go there, never in
  titles, labels or descriptions.
- Merged or closed is the outcome.
- A commit subject says what the change does, not which act did it.
- `main` is linear, with one commit for each merged proposal, and holds the text
  that was applied at the time, legitimate or not.
- A law that split has a branch for each side, under the same rules. Only a union of both is
  a merge commit.

## Engine

- `gitlaw/` knows nothing about any country, procedure or language. Whatever is
  specific goes in `law.yaml`, the templates or the proposals.
- Builds are deterministic: no clocks, randomness or network.
- `publish` never rewrites `main` or the other branches of a law, and never deletes a repository.
- Generated repositories are closed to outsiders. This one accepts issues and
  pull requests.
- Out of scope: law without an official text, or whose parallel authorities do not each have
  their own branch.
- Every feature needs a test. `tests/laws/club-rules` is the example law.

## Data

What only applies to one law goes in `laws/<name>/CLAUDE.md`, in the language of its data.

- Include what would change the text of the law and was enacted or voted on, plus the
  drafts below. Leave out laws that only interpret it, and campaigns that ended without
  a vote, unless they were already published as drafts.
- Without an official text, a proposal only adds a page that sums it up and cites its
  sources. Do not guess which articles it would have changed.
- `superseded_by` is for proposals that lost to another one voted on the same day, not
  for those that merely failed on that day.
- Use official texts and cite the source. Never invent or complete a text: copy it
  with its misprints, and if it is missing, say so and label the proposal.
- Edit an article only if the proposal expressly changed it.
- If sources disagree, say so in the description or in the notes of the review. Between two
  official texts, copy the one of the official gazette.
- If a law does not say when it takes effect, compute it with the general rule of its legal
  system and say so in the notes. If that is not enough, use the best date available.
- If an error is already in the published `main`, `publish` cannot fix it. Leave the data
  as it is, and say in the description of the proposal what is wrong and what the source says.
- Dates are `YYYY-MM-DD`, except inside quoted text.
- Drafts are only for serious campaigns that still lack a text or a confirmed vote. A
  campaign is serious if it has an identifiable promoter, says what it wants to change,
  and has a public document of its own or press coverage. With both a text and a
  confirmed vote, it becomes `open`; if it is abandoned, `closed`.
- A milestone is named after a vote only once that vote is confirmed. Until then it is
  named after what is certain, such as the elections a campaign aims for. Then rename it
  like the others, with its date, and close the drafts that did not make it to the vote.

## Style

- The project is in English. The text of each law stays in its own language, and the user
  chooses the language of the rest of its data.
- Do not add comments about how the engine works in `laws/`; that goes in the README.
- Keep documents short.
- Commits and pull requests carry no AI attribution.
