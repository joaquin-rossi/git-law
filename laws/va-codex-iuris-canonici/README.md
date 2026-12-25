# Code of Canon Law

The history of the Code of Canon Law of the Latin Church in git, since 1983. The
canons are in Latin, the only official text.

- `main` is the text in force at each time.
- Each reform is a pull request. The Pope who promulgated it is in the comments.
- Each version is a release, with the date when the reform was signed as its tag.
- Each canon is a file, in folders that follow the books, parts, titles and chapters.
  The `README.md` of each folder has its heading.

```sh
git log main
git diff v1983-01-25 v2021-05-23
git log main -- '*can-0700.md'
```

The texts are copied from the Acta Apostolicae Sedis, with their misprints. Those of
1983 and 1998 come from a scan, whose evident reading errors were corrected. This is
not an official repository. It is generated with
[git-law](https://github.com/joaquin-rossi/git-law): corrections go there.
