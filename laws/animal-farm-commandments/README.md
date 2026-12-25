# The Seven Commandments

The history of the Seven Commandments of *Animal Farm*, the novel by George Orwell, in git.
They are not a real law. In the novel the wall of the barn is repainted and nobody can prove
it. Here the history remains.

- `main` is what the wall says at each time, in `wall.md`.
- Each change is a pull request. Who read the wall or explained the change is in the comments.
- Each version is a release. The tag `expulsion-chapter-5` marks the last text before
  Snowball was expelled.
- The label `unwitnessed` marks the changes that nobody saw being painted. Their author and
  committer, Squealer and Napoleon, are an inference: each description says what the novel tells.

```sh
git log main
git blame v5 -- wall.md
git diff expulsion-chapter-5 v5
```

The novel gives no years. Everything is dated 1945-08-17, the day it was published, and the
chapter of each change says when it happens in the story. The commits are dated 1970, because
git hosts do not accept earlier dates.

The wall says "freind", as in the novel, where one S is also painted backwards. Only the text
of the wall is copied; the rest is told in other words. *Animal Farm* is by George Orwell, and
its copyright may still be in force in some countries, such as the United States.

This repository is generated with [git-law](https://github.com/joaquin-rossi/git-law):
corrections go there.
