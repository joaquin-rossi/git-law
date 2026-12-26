---
name: law-publish
description: Publish a law on GitHub after its changes are merged into main, and check the result.
argument-hint: "[law]"
disable-model-invocation: true
---

# Publish a law

Publish the law given in `$ARGUMENTS`, by its name in `laws/`. Without one, take the only
law there is, or ask which.

## Limits

- Never delete a repository, or edit a generated one by hand.
- Publish only what is in `origin/main`, never a branch or uncommitted work.
- Do not change data here. If something is wrong, stop and say so.

## 1. Start

1. Read CLAUDE.md, the section "Use" of README.md, and `laws/<law>/law.yaml`.
2. `git fetch`, and work in a clean checkout of `origin/main`. Leave uncommitted work of
   others alone.
3. Create `.venv` as CLAUDE.md says, if it is missing, and run the tests. They have to pass.

## 2. See what will change

```sh
.venv/bin/python -m gitlaw.publish --dry-run laws/<law>
```

- **0:** up to date. Say so and stop.
- **1**, ending in the number of changes: go on. With a traceback instead, it failed: stop.
- **2:** it refuses. Show the error, explain which edit caused it, and stop. Whether to
  delete the repository and start over is up to the user, who does it by hand.

Show the user the changes before publishing: in full if they are few, or else grouped, with
every deletion listed. Say if it creates the repository, since `main` and the pull request
numbers are then fixed.

Go on without asking if the changes come from what was merged since the last time. Ask first if
some do not, such as deleting what someone added by hand on GitHub, or if another run seems
to be publishing the same law.

## 3. Publish

```sh
.venv/bin/python -m gitlaw.publish laws/<law>
```

It pauses between requests, so a new repository takes several minutes: run it in the
background. If it is interrupted, run it again.

## 4. Check

Repeat the dry run. It has to exit with 0. If it does not, publish once more, and if there
are still changes, show them and stop.

Finish by reporting the link, what changed, and any warnings. If the repository is new,
follow "After publishing a new repository" in CLAUDE.md.
