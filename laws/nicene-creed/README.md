# The Nicene Creed

The history of the Nicene Creed in git, since 325, as the Church of Rome received it. It is
not a law, but councils and popes adopted it, changed it and refused to change it.

- `main` is the text that Rome recognized at each time, in `greek.md` and `latin.md`.
- Each change is a pull request, even if it was rejected. The decisions of councils and popes
  are in the comments.
- Each version is a release, with its year as the tag.
- `unconfirmed` marks doubtful data and `missing-text` a change without a text of its time.
  Each description says what is doubtful or missing.

```sh
git log main
git diff --word-diff v0325 v0451 -- greek.md
git diff --word-diff v0451 v1014
```

**One history among several.** The Eastern churches never accepted the *Filioque*, so for them
the text of `v0451` was not changed. Here only the Latin has it: Rome refused to add it to the
Greek.

**The Latin is a translation** until 1546. The versions of 325 and 451 are those of Rusticus,
from the 6th century, who follows the Greek closely. They are not what was sung in each place.
Much of what changes in 1546 is another translation, already in use long before.

**The texts are copied from critical editions**, without mixing them: Schwartz for 325 and 451,
Opitz and Parmentier for 359 and 360, and an edition of the decrees of Trent for 1546. Each
pull request cites its own and tells the main variants. The division into lines is not in the
sources. Square brackets are the editor's.

The commits before 1970 are dated that year, because git hosts do not accept earlier dates. The
real dates are in the messages and the pull requests.

This is not an official repository. It is generated with
[git-law](https://github.com/joaquin-rossi/git-law): corrections go there.
