# Charter of the United Nations

Criteria of this law only. The general ones are in the [CLAUDE.md](../../CLAUDE.md) of
the project.

- Everything is in English, including the Charter, which is equally authentic in Chinese,
  French, Russian and Spanish.
- The Statute of the International Court of Justice is part of the Charter (Article 92). It
  goes in `statute/`, and the rest in `charter/`.
- The official text is the certified true copy of 1945 and the resolutions that amend it.
  The one on un.org changes some spelling and commas: use it only to compare.
- One file for each article, in the folder of its chapter: `article-001.md` in the Charter
  and `article-01.md` in the Statute. Only spacing is made uniform.
- A proposal is an amendment put to the vote in the General Assembly or in one of its
  committees. Leave out votes on whether to call a review conference, and drafts that were
  withdrawn or never voted on, unless they are still promoted.
- An amendment is merged on the day when it takes effect, but goes in `order` by the date of
  its vote in the General Assembly.
- `v<date of entry into force>` and a release mark each text in force.
- Without an official text, the page goes in `proposals/<id>.md`, with the label
  `missing-text`. `unconfirmed` marks doubtful data. The description says which.
