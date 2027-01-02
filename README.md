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
| Approved, but not yet in force | An open pull request |
| A text amended before it passed | Several commits in a branch, one in `main` |
| A law that splits in two | Another branch next to `main` |
| Two that come together | A merge commit |

`main` is always the text that was applied at the time, legitimate or not.

## Laws

- [`ar-constitucion`](laws/ar-constitucion): the Constitution of Argentina since 1853, in
  Spanish, with the acts of its de facto governments. Published as
  [joaquin-rossi/git-law-ar-constitucion](https://github.com/joaquin-rossi/git-law-ar-constitucion).
- [`us-constitution`](laws/us-constitution): the Constitution of the United States since
  1787, in English, with every amendment that got a final vote in either chamber of Congress.
  Published as
  [joaquin-rossi/git-law-us-constitution](https://github.com/joaquin-rossi/git-law-us-constitution).
- [`uy-constitucion`](laws/uy-constitucion): the Constitution of Uruguay since
  1830, in Spanish. Published as
  [joaquin-rossi/git-law-uy-constitucion](https://github.com/joaquin-rossi/git-law-uy-constitucion).
- [`va-codex-iuris-canonici`](laws/va-codex-iuris-canonici): the Code of Canon Law of the
  Latin Church since 1983, in Latin, with everything else in English. Published as
  [joaquin-rossi/git-law-va-codex-iuris-canonici](https://github.com/joaquin-rossi/git-law-va-codex-iuris-canonici).
- [`un-charter`](laws/un-charter): the Charter of the United Nations since 1945, with the
  Statute of the International Court of Justice, in English. Published as
  [joaquin-rossi/git-law-un-charter](https://github.com/joaquin-rossi/git-law-un-charter).
- [`va-universi-dominici-gregis`](laws/va-universi-dominici-gregis): the apostolic constitution
  on the vacancy of the Apostolic See and the election of the Pope since 1996, in Latin, with
  everything else in English. Published as
  [joaquin-rossi/git-law-va-universi-dominici-gregis](https://github.com/joaquin-rossi/git-law-va-universi-dominici-gregis).

## Other texts

They are not laws, but they change like one.

- [`animal-farm-commandments`](laws/animal-farm-commandments): the Seven Commandments of
  *Animal Farm*, the novel by George Orwell, with every change that the wall of the barn hides,
  in English. Published as
  [joaquin-rossi/git-law-animal-farm-commandments](https://github.com/joaquin-rossi/git-law-animal-farm-commandments).
- [`nicene-creed`](laws/nicene-creed): the Nicene Creed since 325, in Greek and Latin,
  with a branch for each tradition. Published as
  [joaquin-rossi/git-law-nicene-creed](https://github.com/joaquin-rossi/git-law-nicene-creed).

## Layout

```
gitlaw/                  the engine, which knows nothing about any country
laws/<name>/
  law.yaml               repository, procedures, kinds of review, order, milestones
  templates/             commit messages, pull requests, reviews and releases
  README.md              README of the generated repository
  proposals/<id>/
    proposal.yaml        authors, dates, reviews, sources
    description.md       body of the pull request
    files/               the files the proposal adds or changes
    versions/<version>/  the same, for each earlier version of the text
```

Each law declares its own rules in `law.yaml`: how it can change, who votes, and
the values that each vote has. A proposal only fills in those values. Every
review also has a `date`, and a `by` if its kind does not already say who votes:

```yaml
# law.yaml
procedures:
  motion:
    required: [room]
    reviews: [assembly]
reviews:
  assembly:
    by: Assembly
    required: [votes_for, votes_against]
```

```yaml
# proposals/2003-fees/proposal.yaml
procedure: motion
values:
  room: Library
reviews:
  - type: assembly
    date: 2003-05-06
    votes_for: 600
    votes_against: 300
```

The [Jinja](https://jinja.palletsprojects.com) templates turn the values into
text, in any language. [`tests/laws/club-rules`](tests/laws/club-rules) is a
small complete example.

Descriptions and templates can link to another proposal with `{pr:<id>}`.

### Repository

```yaml
repository:
  name: example/club-rules
  description: The rules of an invented chess club
  branch: main                      # optional, like the rest
  branches: {}                      # see Branches
  homepage: https://club.invalid
  topics: [chess, rules]
  visibility: public                # or private
```

Everything but the name and the branches can change after publishing. New branches can be added.

### Versions

For a text that was amended on its way, list the earlier versions, oldest first.
A review can say which one it was about; otherwise it is about the final text.
The commit message comes from `templates/version.txt`.

```yaml
versions:
  - id: house
    subject: Charge twenty coins
    author: House
reviews:
  - type: house
    version: house
    date: 2003-04-01
```

The pull request shows every version. Before it is merged, a single commit with
the final text replaces them, and each version stays in `<procedure>/<id>@<version>`.

### Stages

When a law takes effect in parts, each part is a proposal. Those already approved
but not yet in force are `state: open`, with a `base`. A part that takes effect after a later
pull request says so with `merge_after: <id>`: it keeps its number, but reaches
`main` after that one.

### Branches

When a law splits in two that go on separately, each one is a branch. The main one is
`branch`, and any other says after which merged proposal it starts:

```yaml
# law.yaml
repository:
  branch: south
  branches:
    north:
      from: 1960-fees
```

```yaml
# proposals/1971-tea/proposal.yaml
branch: north                       # without it, the main one
```

```yaml
# proposals/1990-union/proposal.yaml
merges: [north]                     # what comes together with its branch
```

The text is never merged by itself: it starts from that of the branch that receives, and the
proposal adds what the union changed, which can be nothing. A union that failed is a proposal
with `merges` and `state: closed`. To copy files from the other branch without a union, use
`restore_from: <id>` and `restore: [<file>]`. If both sides decide on the same thing, each one
has its own proposal.

Pull request numbers and `order` are common to all branches, and each release is compared
with the previous one in its branch. [`tests/laws/two-clubs`](tests/laws/two-clubs) is an example.

### Dates

Dates are `YYYY-MM-DD`, except inside quoted text. Old ones can be incomplete, as
in ISO 8601-2: `1140-05`, `1140`, `1140~` (approximate), `1140?` (uncertain),
`1140%` (both) or `0449/0451` (some time between the two). Negative
years count from zero, so `-0450` is 451 BC.

`law.yaml` says how to word them, and templates just print `{{ date }}`:

```yaml
dates:
  approximate: around {}
  uncertain: '{}, uncertain'
  between: between {} and {}
  bc: '{} BC'
```

Without this section they are printed as written.

## Use

Needs Python 3.11 and git. Publishing also needs the
[GitHub CLI](https://cli.github.com).

```sh
pip install -r requirements.txt
python3 -m unittest
python3 -m gitlaw.build laws/uy-constitucion out/uy-constitucion
python3 -m gitlaw.publish --dry-run laws/uy-constitucion
python3 -m gitlaw.publish laws/uy-constitucion
```

Builds are deterministic: the same input gives the same commit hashes, and the
order in `law.yaml` sets the pull request numbers.

Generated repositories are read-only for everyone else, and nobody can force-push to
`main` or delete it, except in private ones, where free plans do not allow it.
Publishing again updates only what changed: new proposals, descriptions, reviews,
labels, milestones, releases, and the branches of pull requests that were not
merged. Changes made by hand on GitHub are undone: edits are overwritten, what was
deleted is restored, and extra comments, labels, milestones, releases, tags and
branches are deleted.

`--dry-run` lists what would change without changing anything. It exits with 0 if the
repository is up to date, 1 if there is something to publish, and 2 if `publish`
would refuse. Reviews submitted by hand only give a warning, since GitHub cannot
delete them, and so do settings that it is not allowed to read, as in some cloud
environments.

`main`, the other `branches` and the pull request numbers never change once published. If an
edit would rewrite them, `publish` says which proposal is to blame and stops before touching
anything. Add new proposals at the end of `order`, or delete the repository on
GitHub and publish again; `publish` never deletes one. To change the README of a
published repository, add `files/README.md` to a new proposal.

Fix mistakes here, not in the generated repositories.

## License

Copyright (C) 2026-2027 Joaquín Rossi. Licensed under the GNU Affero General Public
License, version 3 or any later version (`AGPL-3.0-or-later`). See
[LICENSE](LICENSE).
