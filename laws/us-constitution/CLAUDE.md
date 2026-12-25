# Constitution of the United States

Criteria of this law. The general ones are in the [CLAUDE.md](../../CLAUDE.md) of the
project.

- A proposal is an amendment that got a final vote in either chamber, even if it never
  left Congress. Leave out votes on cloture or procedure, and on floor amendments.
- A second Congress that votes on the same text is another proposal. Votes of the same
  resolution go together.
- Amendments are added in `amendments/`, and never change `constitution/`. A repealed one
  stays, with the note of the National Archives.
- An amendment gets its number, `amendments/amendment-<nn>.md`, only when it is ratified.
  Until then it is `amendments/<id>.md`. In an adopted one, that is the version `congress`,
  which all the reviews are about, and the final text only adds the number.
- Without an official text, the page goes in `proposals/<id>.md`, labelled `missing-text`.
- `unverified` marks data in doubt, such as a printed text that may not be the one voted
  on. The description says which.
- The date of a ratified amendment is that of the last ratification needed. The first
  digits of its id are that year.
- The tag `amendment-<nn>` and a release mark each ratification, and `original` the text
  of 1787.
- "SEC. 1." and "SECTION 1." become the heading "Section 1". The brackets and notes that
  the National Archives adds are left out.
- Tallies are the official ones. If Voteview or Ames differ, the notes say so.
