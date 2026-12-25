# Charter of the United Nations

The history of the Charter of the United Nations in git, since 1945, with the Statute of
the International Court of Justice, which is part of it.

- `main` is the text in force at each time.
- Each amendment is a pull request, even if it was rejected. The votes and the
  ratification are in the comments.
- Campaigns without a text or a vote are drafts.
- Each version is a release, with the date when it took effect as its tag.
- Each article is a file, in `charter/` or `statute/`, in the folder of its chapter. The
  `README.md` of each folder has its heading.

```sh
git log main
git diff v1945-10-24 v1973-09-24
git log main -- '*article-061.md'
```

The texts are in English. Those in Chinese, French, Russian and Spanish are equally
authentic, but are not here. They are copied from the certified true copy and the
resolutions of the General Assembly. The original comes from a scan, whose evident reading
errors were corrected. This is not an official repository. It is generated with
[git-law](https://github.com/joaquin-rossi/git-law): corrections go there.
