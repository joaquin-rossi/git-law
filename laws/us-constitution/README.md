# Constitution of the United States

The history of the Constitution of the United States in git, since 1787.

- `constitution/` holds the original text. Amendments never change it: they are added
  in `amendments/`, one file each.
- Each pull request is an amendment that a chamber of Congress voted on. The votes are
  in the comments. Those that failed are closed, and those that the States could still
  ratify are open.
- Each ratification is a release. The tag `amendment-19` is the text with the first
  nineteen amendments.

```sh
git log main
git diff amendment-10 amendment-27
```

Commits from before 1970 are dated 1970, because git does not accept earlier dates.
The real date is in the message.

The texts are copied from the cited source, with its misprints. This is not an official
repository. It is generated with [git-law](https://github.com/joaquin-rossi/git-law):
corrections go there.
