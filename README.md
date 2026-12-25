# git-law

Turns the history of a law into a git repository.

| In law | In git |
|---|---|
| A proposal | A branch and a pull request |
| Who proposes it | The commit author, with co-authors |
| Who enacts it | The committer |
| A vote | A review, in a comment |
| Passed or rejected | Merged or closed |
| Repealing a change | A revert |
| A version in force | A tag and a release |
| Voted on the same day | A milestone |
| A campaign without a final text | A draft pull request |

`main` is always the text that was applied at the time, legitimate or not.

## Laws

- [`constitucion-uy`](laws/constitucion-uy): the Constitution of Uruguay since
  1830, in Spanish. Published as
  [joaquin-rossi/constitucion-uy](https://github.com/joaquin-rossi/constitucion-uy).

## Layout

```
gitlaw/                  the engine, which knows nothing about any country
laws/<name>/
  law.yaml               order of the proposals, milestones, labels, wording
  README.md              README of the generated repository
  proposals/<id>/
    proposal.yaml        authors, dates, votes, sources
    description.md       body of the pull request
    files/               the files the proposal adds or changes
```

Descriptions and reviews can link to another proposal with `{pr:<id>}`.
Dates are always `YYYY-MM-DD`, except inside quoted text.

## Use

Needs Python 3.11, git and PyYAML. Publishing also needs the
[GitHub CLI](https://cli.github.com).

```sh
pip install -r requirements.txt
python3 -m unittest
python3 -m gitlaw.build laws/constitucion-uy out/constitucion-uy
python3 -m gitlaw.publish laws/constitucion-uy
```

Builds are deterministic: the same input gives the same commit hashes, and the
order in `law.yaml` sets the pull request numbers.

Generated repositories are read-only for everyone else. To regenerate one,
delete it on GitHub and publish again. `publish` never deletes a repository, and
refuses to touch one with a different history.

Fix mistakes here, not in the generated repositories.
