"""Publish a law on GitHub: branches, pull requests, reviews and releases.

Creates the repository if it does not exist, and otherwise updates only what
changed. Refuses to rewrite published history: for that, delete the repository by
hand first. An interrupted run can be started again.
"""

import argparse
import json
import subprocess
import tempfile
import time
from urllib.parse import quote

from .build import Git, build
from .law import REFERENCE, load, require

PAUSE = 1  # Seconds between requests that create content.

# Outsiders can only read. GitHub does not let a public repository block forks.
SETTINGS = {
    "has_issues": False,
    "has_wiki": False,
    "has_projects": False,
    "has_discussions": False,
    "pull_request_creation_policy": "collaborators_only",
}


def render_title(law, proposal):
    return law.render("pull-request-title.txt", proposal=proposal)


def render_body(law, proposal):
    return law.render("pull-request.md", proposal=proposal)


def render_reviews(law, proposal):
    """One comment for each review, plus one if another proposal won."""
    comments = [
        law.render(f"reviews/{review['type']}.md", proposal=proposal, **review) for review in proposal.reviews
    ]
    if proposal.superseded_by:
        comments.append(law.render("superseded.md", proposal=proposal))
    return comments


def render_releases(law):
    """Name, tag and notes of each release, oldest first."""
    releases, changes, previous = [], [], None
    for id in law.history:
        proposal = law.proposals[id]
        if proposal.state != "merged":
            continue
        if proposal is not law.root:
            changes.append(proposal)
        if proposal.release:
            tag = proposal.tags[0]
            notes = law.render("release.md", proposal=proposal, changes=changes, previous=previous, tag=tag)
            releases.append((proposal.release, tag, notes))
            changes, previous = [], tag
    return releases


class GitHub:
    def __init__(self, repo):
        self.repo = repo

    def call(self, method, path, data=None, missing_ok=False):
        command = ["gh", "api", "-X", method, path]
        if data is not None:
            command += ["--input", "-"]
        for wait in (15, 60, 180, None):
            result = subprocess.run(
                command, input=None if data is None else json.dumps(data), capture_output=True, text=True
            )
            if not result.returncode:
                return json.loads(result.stdout) if result.stdout.strip() else None
            if missing_ok and "HTTP 404" in result.stderr:
                return None
            retry = any(s in result.stderr for s in ("rate limit", "HTTP 429", "HTTP 50"))
            if not retry or wait is None:
                raise RuntimeError(f"{method} {path}: {result.stderr.strip()}")
            time.sleep(wait)

    def repository(self, method, path, data=None):
        return self.call(method, f"repos/{self.repo}/{path}".rstrip("/"), data)

    def every(self, path):
        items, page = [], 1
        while batch := self.repository("GET", f"{path}{'&' if '?' in path else '?'}per_page=100&page={page}"):
            items += batch
            page += 1
        return items


def same(one, other):
    """Compare texts as GitHub returns them, which can change the line endings."""
    return (one or "").replace("\r\n", "\n").strip() == (other or "").replace("\r\n", "\n").strip()


def differences(current, wanted):
    return {key: value for key, value in wanted.items() if current.get(key) != value}


class Publisher:
    def __init__(self, law, result, github, remote):
        self.law, self.result, self.github, self.remote = law, result, github, remote
        self.git = Git(result.path)
        self.main = f"refs/heads/{law.repository.branch}"
        self.pulls = {}  # Pull request number -> what GitHub knows about it.
        self.milestones = {}  # Title -> number.

    def push(self, *refs):
        self.git("push", "-q", self.remote, *refs)

    def get(self, path):
        return self.github.repository("GET", path)

    def change(self, method, path, data=None):
        time.sleep(PAUSE)
        return self.github.repository(method, path, data)

    def remote_refs(self):
        lines = self.git("ls-remote", self.remote).splitlines()
        return {ref: commit for commit, ref in (line.split("\t") for line in lines) if ref != "HEAD"}

    def publish(self):
        current = self.create()
        refs = self.remote_refs()
        self.pulls = {pull["number"]: pull for pull in self.github.every("pulls?state=all")}
        self.check(refs)
        self.settings(current)
        if self.main not in refs:
            self.push(f"{self.result.commits[self.law.root.id]}:{self.main}")
        self.labels()
        self.create_milestones()
        self.pull_requests()
        self.links()
        self.close_milestones()
        self.refs(refs)
        self.releases()
        for number, pull in self.pulls.items():
            if not pull.get("locked"):
                self.github.repository("PUT", f"issues/{number}/lock", {})
        self.verify()

    def create(self):
        """Create the repository if it does not exist, and return what GitHub knows about it."""
        repository = self.law.repository
        current = self.github.call("GET", f"repos/{repository.name}", missing_ok=True)
        if current is None:
            name, private = repository.name.split("/")[1], repository.visibility == "private"
            data = {"name": name, "description": repository.description, "private": private}
            current = self.github.call("POST", "user/repos", data)
            time.sleep(3)
        return current

    def settings(self, current):
        repository = self.law.repository
        wanted = {**SETTINGS, **{key: getattr(repository, key) for key in ("description", "homepage", "visibility")}}
        # GitHub returns null for an empty text.
        if changed := {key: value for key, value in wanted.items() if (current.get(key) or "") != (value or "")}:
            self.change("PATCH", "", changed)
        if set(current.get("topics") or []) != set(repository.topics):
            self.change("PUT", "topics", {"names": repository.topics})
        if self.get("actions/permissions")["enabled"]:
            self.change("PUT", "actions/permissions", {"enabled": False})

    def check(self, refs):
        """Before changing anything, refuse what would rewrite published history."""
        law, commits = self.law, self.result.commits
        branch = law.repository.branch
        heads = [ref for ref in refs if ref.startswith("refs/heads/")]
        require(self.main in refs or not heads, f"{law.repository.name} has no {branch}: its branch cannot be renamed")
        if self.main in refs:
            self.git("fetch", "-q", self.remote, self.main)
            published = self.git("rev-list", "--reverse", "FETCH_HEAD").split()
            merged = [id for id in law.history if law.proposals[id].state == "merged"]
            for number, commit in enumerate(published):
                require(number < len(merged), f"{branch} has {len(published)} commits, but the law only {len(merged)}")
                require(
                    commit == commits[merged[number]],
                    f"{merged[number]} would rewrite {branch}. If it is newly merged, use merge_after. "
                    f"Otherwise delete {law.repository.name} and publish it again",
                )
        for number, pull in self.pulls.items():
            require(number < len(law.order), f"#{number} is not in the law")
            proposal = law.pull_requests[number - 1]
            require(pull["head"]["ref"] == proposal.branch, f"#{number} is {pull['head']['ref']}, not {proposal.branch}")
            if pull["merged_at"]:
                require(proposal.state == "merged", f"#{number} {proposal.id} is already merged")

    def labels(self):
        current = {label["name"]: label for label in self.github.every("labels")}
        for name in sorted(set(current) - set(self.law.labels)):
            self.github.repository("DELETE", f"labels/{quote(name)}")
        for name, label in self.law.labels.items():
            if name not in current:
                self.change("POST", "labels", {"name": name, **label})
            elif changed := differences(current[name], label):
                self.change("PATCH", f"labels/{quote(name)}", changed)

    def create_milestones(self):
        self.milestones = {m["title"]: m["number"] for m in self.github.every("milestones?state=all")}
        for title in self.law.milestones["close"] + self.law.milestones["open"]:
            if title not in self.milestones:
                self.milestones[title] = self.change("POST", "milestones", {"title": title})["number"]

    def close_milestones(self):
        for milestone in self.github.every("milestones?state=all"):
            title, path = milestone["title"], f"milestones/{milestone['number']}"
            state = "closed" if title in self.law.milestones["close"] else "open"
            if title not in self.law.milestones["close"] + self.law.milestones["open"]:
                self.change("DELETE", path)
            elif milestone["state"] != state:
                self.change("PATCH", path, {"state": state})

    def pull_requests(self):
        waiting = []  # Open pull requests whose result is still pending.

        def settle():
            for proposal in waiting:
                self.settle(proposal)
            waiting.clear()

        for proposal in self.law.pull_requests:
            # Proposals voted on the same day stay open together, unless one
            # starts from another.
            if waiting and (
                not proposal.date.exact
                or waiting[0].date != proposal.date
                or self.law.merged_with(self.law.opened_on(proposal)) in waiting
            ):
                settle()
            self.open(proposal)
            waiting.append(proposal)
        settle()

    def open(self, proposal):
        """Create the pull request, or update its text."""
        law, number = self.law, proposal.number
        title, body = render_title(law, proposal), render_body(law, proposal)
        if number not in self.pulls:
            versions = self.result.versions[proposal.id].values()
            first = next(iter(versions), self.result.heads[proposal.id])
            self.push(f"+{first}:refs/heads/{proposal.branch}")
            pull = self.change("POST", "pulls", {
                "title": title,
                "head": proposal.branch,
                "base": law.repository.branch,
                "body": body,
                "draft": proposal.state == "draft",
            })
            require(pull["number"] == number, f"{proposal.id} got number {pull['number']}")
            self.pulls[number] = pull
            print(f"#{number} {title}", flush=True)
        pull = self.pulls[number]
        if not same(pull["title"], title) or not same(pull["body"], body):
            self.update(proposal, title=title, body=body)
        labels = {label["name"] for label in pull["labels"]}
        milestone = (pull["milestone"] or {}).get("title", "")
        if labels != set(proposal.labels) or milestone != proposal.milestone:
            data = {"labels": proposal.labels, "milestone": self.milestones.get(proposal.milestone)}
            self.change("PATCH", f"issues/{number}", data)

    def update(self, proposal, **data):
        self.pulls[proposal.number] = self.change("PATCH", f"pulls/{proposal.number}", data)

    def settle(self, proposal):
        """Post the reviews, and leave the pull request in its final state."""
        number, path = proposal.number, f"issues/{proposal.number}/comments"
        head = self.result.heads[proposal.id]
        pull = self.pulls[number]
        if pull["state"] == "closed" and not pull["merged_at"]:
            # GitHub ignores what is pushed to a closed pull request.
            if proposal.state != "closed" or pull["head"]["sha"] != head:
                self.update(proposal, state="open")
        is_open = self.pulls[number]["state"] == "open"
        if is_open and pull["draft"] != (proposal.state == "draft"):
            name = "convertPullRequestToDraft" if proposal.state == "draft" else "markPullRequestReadyForReview"
            query = f"mutation($id: ID!) {{ {name}(input: {{pullRequestId: $id}}) {{ clientMutationId }} }}"
            self.github.call("POST", "graphql", {"query": query, "variables": {"id": pull["node_id"]}})

        current, wanted = self.github.every(path), render_reviews(self.law, proposal)
        for index, body in enumerate(wanted):
            if index >= len(current):
                version = proposal.reviews[index]["version"] if index < len(proposal.reviews) else None
                if is_open:
                    self.move(proposal, self.result.versions[proposal.id][version.id] if version else head)
                self.change("POST", path, {"body": body})
            elif not same(current[index]["body"], body):
                self.change("PATCH", f"issues/comments/{current[index]['id']}", {"body": body})
        for comment in current[len(wanted):]:
            self.change("DELETE", f"issues/comments/{comment['id']}")

        if is_open:
            self.move(proposal, head)
        if proposal.state == "merged" and not proposal.merge_after:
            self.merge(proposal)
        elif proposal.state == "closed" and is_open:
            self.update(proposal, state="closed")

    def move(self, proposal, commit):
        """Point the branch of an open pull request to another commit."""
        number = proposal.number
        if self.pulls[number]["head"]["sha"] == commit:
            return
        self.push(f"+{commit}:refs/heads/{proposal.branch}")
        for _ in range(30):
            self.pulls[number] = self.get(f"pulls/{number}")
            if self.pulls[number]["head"]["sha"] == commit:
                return
            time.sleep(PAUSE)
        raise RuntimeError(f"#{number} did not move to {commit}")

    def merge(self, proposal):
        """Moving main to the same commit marks the pull request as merged."""
        commit = self.result.commits[proposal.id]
        if not self.pulls[proposal.number]["merged_at"]:
            self.move(proposal, commit)
            self.push(f"{commit}:{self.main}")
        for other in self.law.pull_requests:
            if other.merge_after == proposal.id:
                self.merge(other)

    def links(self):
        """References to later pull requests only become links once those exist.

        A line break at the end marks the ones that were saved again.
        """
        for pull in self.github.every("pulls?state=all"):
            proposal = self.law.pull_requests[pull["number"] - 1]
            numbers = [self.law.proposals[id].number for id in REFERENCE.findall(proposal.description)]
            if any(number > proposal.number for number in numbers) and not pull["body"].endswith("\n"):
                self.update(proposal, body=render_body(self.law, proposal) + "\n")

    def refs(self, before):
        """Push the tags and the versions, and remove the ones that are gone."""
        wanted = {}
        for proposal in self.law.proposals.values():
            commits = self.result.versions[proposal.id]
            wanted |= {f"refs/tags/{tag}": self.result.commits[proposal.id] for tag in proposal.tags}
            wanted |= {f"refs/heads/{version.branch}": commits[version.id] for version in proposal.versions}
        gone = [ref for ref in before if ref not in wanted and (ref.startswith("refs/tags/") or "@" in ref)]
        changed = [f"+{commit}:{ref}" for ref, commit in wanted.items() if before.get(ref) != commit]
        if changed or gone:
            self.push(*changed, *(f":{ref}" for ref in gone))

    def releases(self):
        current = {release["tag_name"]: release for release in self.github.every("releases")}
        releases = render_releases(self.law)
        for name, tag, notes in releases:
            old = current.pop(tag, None)
            if old is None:
                latest = "true" if tag == releases[-1][1] else "false"
                data = {"tag_name": tag, "name": name, "body": notes, "make_latest": latest}
                self.change("POST", "releases", data)
            elif not same(old["name"], name) or not same(old["body"], notes):
                self.change("PATCH", f"releases/{old['id']}", {"name": name, "body": notes})
        for release in current.values():
            self.change("DELETE", f"releases/{release['id']}")

    def verify(self):
        """Compare the states and commits on GitHub, which can take a while."""
        for _ in range(20):
            wrong = []
            for pull in self.github.every("pulls?state=all"):
                proposal = self.law.pull_requests[pull["number"] - 1]
                state = "merged" if pull["merged_at"] else "draft" if pull["draft"] else pull["state"]
                if state != proposal.state or pull["head"]["sha"] != self.result.commits[proposal.id]:
                    wrong.append(f"#{pull['number']} is {state}, not {proposal.state}")
            if self.remote_refs().get(self.main) != self.result.main:
                wrong.append(f"{self.law.repository.branch} is behind")
            if not wrong:
                return
            time.sleep(3)
        raise RuntimeError(", ".join(wrong))


def publish(law, result, github=None, remote=""):
    remote = remote or f"git@github.com:{law.repository.name}.git"
    Publisher(law, result, github or GitHub(law.repository.name), remote).publish()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("law", help="for example, laws/constitucion-uruguay")
    args = parser.parse_args()
    law = load(args.law)
    with tempfile.TemporaryDirectory() as directory:
        publish(law, build(law, directory))
    print(f"https://github.com/{law.repository.name}")


if __name__ == "__main__":
    main()
