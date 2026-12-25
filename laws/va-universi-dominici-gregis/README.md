# Universi Dominici Gregis

The history of the apostolic constitution Universi Dominici Gregis in git, since 1996.
It sets the rules for the vacancy of the Apostolic See and for the election of the Pope.
The text is in Latin, the official one.

- `main` is the text in force at each time.
- Each reform is a pull request. The Pope who promulgated it is in the comments.
- Each version is a release, with the date when it was signed as its tag.
- Each number is a file, in folders that follow the parts and chapters. The `README.md` of
  each folder has its heading. The introduction is in `prooemium.md` and the closing in
  `promulgatio.md`.

```sh
git log main
git diff v1996-02-22 v2013-02-22
git log main -- '*n-75.md'
```

The texts are copied from the Acta Apostolicae Sedis, with their misprints. The one of 1996
comes from a scan, whose evident reading errors were corrected. This is not an official
repository. It is generated with [git-law](https://github.com/joaquin-rossi/git-law):
corrections go there.
