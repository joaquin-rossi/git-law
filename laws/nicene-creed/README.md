# The Nicene Creed

The history of the Nicene Creed in git, since 325. It is not a law, but councils and popes
adopted it, changed it and refused to change it.

Each tradition is a branch, with its text in `greek.md` and `latin.md`:

- `west`, the main one, is the text that Rome recognized at each time, up to the Council of Trent.
- `east` leaves it after 451. The Eastern churches never accepted the *Filioque*, so nothing
  changes there.
- `homoean` leaves it after 325. It is the creed without the word "substance", which others
  followed for centuries after Rome rejected it.

Each change is a pull request to its branch, even if it was rejected. The decisions of councils
and popes are in the comments. Each version is a release. `unconfirmed` marks doubtful data and
`missing-text` a change without a text of its time. Each description says what is doubtful or
missing.

```sh
git log --graph --oneline west east homoean
git diff --word-diff v0325 v0451 -- greek.md
git diff --word-diff east v1014 -- latin.md
```

**A branch starts at the last text that it shares**, not when the churches separated. Those of
East and West did it centuries after 451.

**The Latin is a translation**, later than the Greek. That of 325 was copied by Hilary of Poitiers
some thirty years later. That of 451 is the one that Rome used in baptism, from a manuscript of
the 7th or 8th century. In `east` it only stays as it was in 451: its churches use the Greek and other
translations.

**The texts are copied from critical editions**, without mixing them. In Greek, Schwartz for 325
and 451, and Opitz and Parmentier for 359 and 360. In Latin, Feder for 325, Wilson for 451, and an
edition of the decrees of Trent for 1546. Each pull request cites its own and tells the main
variants. The division into lines is not in the sources. Square brackets are the editor's.

The commits before 1970 are dated that year, because git hosts do not accept earlier dates. The
real dates are in the messages and the pull requests.

This is not an official repository. It is generated with
[git-law](https://github.com/joaquin-rossi/git-law): corrections go there.
