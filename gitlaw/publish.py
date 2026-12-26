"""Publish a law on GitHub: branches, pull requests, reviews and releases.

Creates the repository if it does not exist, and otherwise updates only what
changed. Refuses to rewrite published history: for that, delete the repository by
hand first. An interrupted run can be started again.

With --dry-run it only says what it would do. It then exits with 0 if everything is
up to date, 1 if there is something to publish, and 2 if it would refuse.
"""

import argparse
import json
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

from .build import Git, build
from .law import REFERENCE, LawError, load, require

PAUSE = 1  # Seconds between requests that create content.

# Outsiders can only read. GitHub does not let a public repository block forks.
SETTINGS = {
    "has_issues": False,
    "has_wiki": False,
    "has_projects": False,
    "has_discussions": False,
    "pull_request_creation_policy": "collaborators_only",
    "delete_branch_on_merge": False,
}

# Dependabot has nothing to do here, and reports are open to outsiders. The updates
# go before the alerts, which turn them off too.
SECURITY = {
    "security updates": "automated-security-fixes",
    "vulnerability alerts": "vulnerability-alerts",
    "vulnerability reports": "private-vulnerability-reporting",
}

# Nobody can rewrite or delete the branches of the law. Pushing to them has to stay possible.
PROTECTION = {
    "enforce_admins": True,
    "allow_force_pushes": False,
    "allow_deletions": False,
    "required_status_checks": None,
    "required_pull_request_reviews": None,
    "restrictions": None,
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
    releases = {}
    for branch in [law.repository.branch, *law.repository.branches]:
        changes, previous = [], None
        for id in law.line(branch):
            proposal = law.proposals[id]
            if proposal is not law.root:
                changes.append(proposal)
            if proposal.release:
                tag = proposal.tags[0]
                if id not in releases:
                    notes = law.render("release.md", proposal=proposal, changes=changes, previous=previous, tag=tag)
                    releases[id] = proposal.release, tag, notes
                changes, previous = [], tag
    return [releases[id] for id in law.history if id in releases]


def latest_release(law):
    """The tag of the last release of the main branch."""
    tags = [law.proposals[id].tags[0] for id in law.line(law.repository.branch) if law.proposals[id].release]
    return tags[-1] if tags else ""


class Forbidden(RuntimeError):
    """GitHub, or a proxy on the way, refuses to answer."""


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
                return json.loads(result.stdout) if result.stdout.strip() else {}
            if missing_ok and "HTTP 404" in result.stderr:
                return None
            retry = any(s in result.stderr for s in ("rate limit", "HTTP 429", "HTTP 50"))
            if not retry or wait is None:
                error = Forbidden if "HTTP 403" in result.stderr and not retry else RuntimeError
                raise error(f"{method} {path}: {result.stderr.strip()}")
            time.sleep(wait)

    def repository(self, method, path, data=None, missing_ok=False):
        return self.call(method, f"repos/{self.repo}/{path}".rstrip("/"), data, missing_ok)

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
    """Every change goes through push or change, which a dry run only writes down."""

    def __init__(self, law, result, github, remote, dry=False):
        self.law, self.result, self.github, self.remote, self.dry = law, result, github, remote, dry
        self.changes = []  # What was done, or would be.
        self.missing = False  # A dry run of a repository that does not exist.
        self.git = Git(result.path)
        # Log in as the GitHub CLI, so that it is the only thing to set up.
        self.git.env |= {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "credential.helper",
            "GIT_CONFIG_VALUE_0": "!gh auth git-credential",
            "GIT_TERMINAL_PROMPT": "0",
        }
        self.main = f"refs/heads/{law.repository.branch}"
        self.branches = [law.repository.branch, *law.repository.branches]
        self.pulls = {}  # Pull request number -> what GitHub knows about it.
        self.milestones = {}  # Title -> what GitHub knows about it.
        self.published = {}  # Ref on GitHub -> commit.
        self.comments = {}  # Pull request number -> its comments.

    def note(self, what):
        self.changes.append(what)
        print(what, flush=True)

    def push(self, what, *refs):
        if what:
            self.note(what)
        if not self.dry:
            self.git("push", "-q", self.remote, *refs)
        for commit, ref in (ref.lstrip("+").split(":") for ref in refs):
            self.published[ref] = commit
            if not commit:
                del self.published[ref]

    def change(self, what, method, path, data=None):
        """Returns what GitHub answers, which is nothing in a dry run."""
        self.note(what)
        if not self.dry:
            time.sleep(PAUSE)
            return self.github.repository(method, path, data)

    def get(self, path):
        return self.github.repository("GET", path)

    def setting(self, path, wanted):
        """What GitHub knows about a setting. A dry run that cannot read it assumes it is as wanted."""
        try:
            return self.github.repository("GET", path, missing_ok=True)
        except Forbidden:
            if not self.dry:
                raise
            print(f"warning: cannot read {path}, so it was not checked", file=sys.stderr)
            return wanted

    def every(self, path):
        return [] if self.missing else self.github.every(path)

    def remote_refs(self):
        if self.missing:
            return {}
        lines = self.git("ls-remote", self.remote).splitlines()
        return {ref: commit for commit, ref in (line.split("\t") for line in lines) if ref != "HEAD"}

    def publish(self):
        current = self.create()
        self.published = self.remote_refs()
        self.pulls = {pull["number"]: pull for pull in self.every("pulls?state=all")}
        self.check(self.published)
        self.settings(current)
        self.extras()
        if self.main not in self.published:
            self.push("push the first text", f"{self.result.commits[self.law.root.id]}:{self.main}")
        for branch in self.branches:
            if f"refs/heads/{branch}" in self.published:
                self.protect(branch)
        self.labels()
        self.create_milestones()
        self.pull_requests()
        for branch in self.law.repository.branches:
            self.start(branch)
        self.links()
        self.close_milestones()
        self.refs()
        self.releases()
        for number, pull in self.pulls.items():
            if not pull.get("locked"):
                self.change(f"#{number}: lock", "PUT", f"issues/{number}/lock", {})
        if not self.dry:
            self.verify()

    def create(self):
        """Create the repository if it does not exist, and return what GitHub knows about it."""
        repository = self.law.repository
        current = self.github.call("GET", f"repos/{repository.name}", missing_ok=True)
        if current is None:
            name, private = repository.name.split("/")[1], repository.visibility == "private"
            data = {"name": name, "description": repository.description, "private": private}
            self.note(f"create {repository.name}")
            if self.dry:
                self.missing = True
                return data
            current = self.github.call("POST", "user/repos", data)
            time.sleep(3)
        return current

    def settings(self, current):
        repository = self.law.repository
        wanted = {**SETTINGS, **{key: getattr(repository, key) for key in ("description", "homepage", "visibility")}}
        # GitHub returns null for an empty text.
        if changed := {key: value for key, value in wanted.items() if (current.get(key) or "") != (value or "")}:
            self.change(f"settings: {', '.join(changed)}", "PATCH", "", changed)
        if set(current.get("topics") or []) != set(repository.topics):
            self.change("settings: topics", "PUT", "topics", {"names": repository.topics})
        if self.missing or self.setting("actions/permissions", {"enabled": False})["enabled"]:
            self.change("settings: disable actions", "PUT", "actions/permissions", {"enabled": False})
        for name, path in SECURITY.items():
            if name == "vulnerability reports" and repository.visibility == "private":
                continue  # Only public repositories have them.
            # GitHub answers 404 to what is off, or says if it is enabled, or nothing at all.
            found = {} if self.missing else self.setting(path, None)
            if found is not None and found.get("enabled", True):
                self.change(f"settings: disable {name}", "DELETE", path)

    def start(self, branch):
        """Create a branch where it leaves another one, unless it exists."""
        ref = f"refs/heads/{branch}"
        if ref not in self.published:
            self.push(f"start {branch}", f"{self.result.commits[self.law.start(branch)]}:{ref}")
            self.protect(branch)

    def protect(self, branch):
        repository = self.law.repository
        if repository.visibility == "private":
            return  # Free plans do not allow it.
        path = f"branches/{quote(branch, safe='')}/protection"
        current = None if self.missing else self.setting(path, {"enforce_admins": {}})
        # Each rule is an object, which says if it is enabled or only appears when it is.
        # Requiring signatures is not part of what the PUT below sets.
        rules = {
            name for name, rule in (current or {}).items()
            if isinstance(rule, dict) and rule.get("enabled", True) and name != "required_signatures"
        }
        if rules != {"enforce_admins"}:
            self.change(f"settings: protect {branch}", "PUT", path, PROTECTION)

    def check(self, refs):
        """Before changing anything, refuse what would rewrite published history."""
        law, commits = self.law, self.result.commits
        main = law.repository.branch
        heads = [ref for ref in refs if ref.startswith("refs/heads/")]
        require(self.main in refs or not heads, f"{law.repository.name} has no {main}: its branch cannot be renamed")
        rewritten = {}  # Proposal id -> branch.
        for branch in self.branches:
            if f"refs/heads/{branch}" not in refs:
                continue
            self.git("fetch", "-q", self.remote, f"refs/heads/{branch}")
            published = self.git("rev-list", "--reverse", "--first-parent", "FETCH_HEAD").split()
            merged = law.line(branch)
            for number, commit in enumerate(published):
                require(number < len(merged), f"{branch} has {len(published)} commits, but the law only {len(merged)}")
                if commit != commits[merged[number]]:
                    rewritten[merged[number]] = branch
                    break
        # Merging a branch carries its changes, so the first one is to blame.
        for id in law.history:
            require(
                id not in rewritten,
                f"{id} would rewrite {rewritten.get(id)}. If it is newly merged, use merge_after. "
                f"Otherwise delete {law.repository.name} and publish it again",
            )
        for number, pull in self.pulls.items():
            require(number < len(law.order), f"#{number} is not in the law")
            proposal = law.pull_requests[number - 1]
            require(pull["head"]["ref"] == proposal.head, f"#{number} is {pull['head']['ref']}, not {proposal.head}")
            base = pull["base"]["ref"]
            require(base == proposal.branch, f"#{number} goes to {base}, not {proposal.branch}")
            if pull["merged_at"]:
                require(proposal.state == "merged", f"#{number} {proposal.id} is already merged")

    def extras(self):
        """Read the comments, and remove what this program never writes."""
        for comment in sorted(self.every("issues/comments"), key=lambda comment: comment["id"]):
            self.comments.setdefault(int(comment["issue_url"].split("/")[-1]), []).append(comment)
        for comment in self.every("pulls/comments"):
            number = comment["pull_request_url"].split("/")[-1]
            self.change(f"#{number}: delete a comment on a line", "DELETE", f"pulls/comments/{comment['id']}")
        for comment in self.every("comments"):
            commit = comment["commit_id"][:7]
            self.change(f"commit {commit}: delete a comment", "DELETE", f"comments/{comment['id']}")
        for number in self.pulls:
            # Without a text, it only held comments on lines.
            if any(review["body"] or review["state"] != "COMMENTED" for review in self.every(f"pulls/{number}/reviews")):
                print(f"warning: #{number} has a review added by hand, and GitHub cannot delete it", file=sys.stderr)

    def labels(self):
        current = {label["name"]: label for label in self.every("labels")}
        for name in sorted(set(current) - set(self.law.labels)):
            self.change(f"label {name}: delete", "DELETE", f"labels/{quote(name)}")
        for name, label in self.law.labels.items():
            if name not in current:
                self.change(f"label {name}: create", "POST", "labels", {"name": name, **label})
            elif changed := differences(current[name], label):
                self.change(f"label {name}: edit", "PATCH", f"labels/{quote(name)}", changed)

    def create_milestones(self):
        self.milestones = {m["title"]: m for m in self.every("milestones?state=all")}
        for title in self.law.milestones["close"] + self.law.milestones["open"]:
            if title not in self.milestones:
                new = self.change(f"milestone {title}: create", "POST", "milestones", {"title": title})
                self.milestones[title] = new or {"number": None, "state": "open"}

    def close_milestones(self):
        for title, milestone in self.milestones.items():
            path = f"milestones/{milestone['number']}"
            state = "closed" if title in self.law.milestones["close"] else "open"
            if title not in self.law.milestones["close"] + self.law.milestones["open"]:
                self.change(f"milestone {title}: delete", "DELETE", path)
            elif milestone["state"] != state:
                self.change(f"milestone {title}: {state}", "PATCH", path, {"state": state})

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
                or any(self.law.merged_with(id) in waiting for id in self.needs(proposal))
            ):
                settle()
            self.open(proposal)
            waiting.append(proposal)
        settle()

    def needs(self, proposal):
        """What has to be merged before its pull request is opened."""
        return [self.law.opened_on(proposal), *(self.law.tip(name, proposal.number) for name in proposal.merges)]

    def open(self, proposal):
        """Create the pull request, or update its text."""
        law, number = self.law, proposal.number
        title, body = render_title(law, proposal), render_body(law, proposal)
        if number not in self.pulls:
            if proposal.branch != law.repository.branch:
                self.start(proposal.branch)
            versions = self.result.versions[proposal.id].values()
            first = next(iter(versions), self.result.heads[proposal.id])
            data = {"title": title, "body": body, "draft": proposal.state == "draft"}
            self.push(None, f"+{first}:refs/heads/{proposal.head}")
            pull = self.change(f"#{number}: open, {title}", "POST", "pulls", {
                **data, "head": proposal.head, "base": proposal.branch,
            }) or {
                **data, "number": number, "node_id": None, "state": "open", "merged_at": None, "labels": [],
                "assignees": [], "milestone": None, "head": {"ref": proposal.head, "sha": first},
                "base": {"ref": proposal.branch},
            }
            require(pull["number"] == number, f"{proposal.id} got number {pull['number']}")
            self.pulls[number] = pull
        pull = self.pulls[number]
        if not same(pull["title"], title) or not same(pull["body"], body):
            self.update("edit the text", proposal, title=title, body=body)
        labels = {label["name"] for label in pull["labels"]}
        milestone = (pull["milestone"] or {}).get("title", "")
        if labels != set(proposal.labels) or milestone != proposal.milestone:
            data = {"labels": proposal.labels, "milestone": self.milestones.get(proposal.milestone, {}).get("number")}
            self.change(f"#{number}: labels and milestone", "PATCH", f"issues/{number}", data)
        if pull["assignees"]:
            self.change(f"#{number}: remove the assignees", "PATCH", f"issues/{number}", {"assignees": []})

    def update(self, what, proposal, **data):
        number = proposal.number
        new = self.change(f"#{number}: {what}", "PATCH", f"pulls/{number}", data)
        self.pulls[number] = new or {**self.pulls[number], **data}

    def settle(self, proposal):
        """Post the reviews, and leave the pull request in its final state."""
        number, path = proposal.number, f"issues/{proposal.number}/comments"
        head = self.result.heads[proposal.id]
        pull = self.pulls[number]
        if pull["state"] == "closed" and not pull["merged_at"]:
            # GitHub ignores what is pushed to a closed pull request.
            if proposal.state != "closed" or pull["head"]["sha"] != head:
                if f"refs/heads/{proposal.head}" not in self.published:
                    self.push(f"#{number}: restore the branch", f"{pull['head']['sha']}:refs/heads/{proposal.head}")
                self.update("reopen", proposal, state="open")
        is_open = self.pulls[number]["state"] == "open"
        if is_open and pull["draft"] != (proposal.state == "draft"):
            name = "convertPullRequestToDraft" if proposal.state == "draft" else "markPullRequestReadyForReview"
            query = f"mutation($id: ID!) {{ {name}(input: {{pullRequestId: $id}}) {{ clientMutationId }} }}"
            self.note(f"#{number}: {'back to draft' if proposal.state == 'draft' else 'ready for review'}")
            if not self.dry:
                self.github.call("POST", "graphql", {"query": query, "variables": {"id": pull["node_id"]}})

        current = self.comments.get(number, [])
        wanted = render_reviews(self.law, proposal)
        for index, body in enumerate(wanted):
            if index >= len(current):
                version = proposal.reviews[index]["version"] if index < len(proposal.reviews) else None
                if is_open:
                    self.move(proposal, self.result.versions[proposal.id][version.id] if version else head)
                self.change(f"#{number}: add comment {index + 1}", "POST", path, {"body": body})
            elif not same(current[index]["body"], body):
                path_to = f"issues/comments/{current[index]['id']}"
                self.change(f"#{number}: edit comment {index + 1}", "PATCH", path_to, {"body": body})
        for comment in current[len(wanted):]:
            self.change(f"#{number}: delete a comment", "DELETE", f"issues/comments/{comment['id']}")

        if is_open:
            self.move(proposal, head)
        if proposal.state == "merged" and not proposal.merge_after:
            self.merge(proposal)
        elif proposal.state == "closed" and is_open:
            self.update("close", proposal, state="closed")

    def move(self, proposal, commit):
        """Point the branch of an open pull request to another commit."""
        number = proposal.number
        if self.pulls[number]["head"]["sha"] == commit:
            return
        self.push(f"#{number}: move to {commit[:7]}", f"+{commit}:refs/heads/{proposal.head}")
        if self.dry:
            self.pulls[number]["head"] = {**self.pulls[number]["head"], "sha": commit}
            return
        for _ in range(30):
            self.pulls[number] = self.get(f"pulls/{number}")
            if self.pulls[number]["head"]["sha"] == commit:
                return
            time.sleep(PAUSE)
        raise RuntimeError(f"#{number} did not move to {commit}")

    def merge(self, proposal):
        """Moving its branch to the same commit marks the pull request as merged."""
        commit = self.result.commits[proposal.id]
        if not self.pulls[proposal.number]["merged_at"]:
            self.move(proposal, commit)
            self.push(f"#{proposal.number}: merge", f"{commit}:refs/heads/{proposal.branch}")
        for other in self.law.pull_requests:
            if other.merge_after == proposal.id:
                self.merge(other)

    def links(self):
        """References to later pull requests only become links once those exist.

        A line break at the end marks the ones that were saved again.
        """
        for proposal in self.law.pull_requests:
            numbers = [self.law.proposals[id].number for id in REFERENCE.findall(proposal.description)]
            if any(number > proposal.number for number in numbers) and not (
                self.pulls[proposal.number]["body"].endswith("\n")
            ):
                self.update("save the links again", proposal, body=render_body(self.law, proposal) + "\n")

    def refs(self):
        """Push the tags and the branches that are missing, and remove any other."""
        wanted = {f"refs/heads/{name}": commit for name, commit in self.result.branches.items()}
        for proposal in self.law.proposals.values():
            commits = self.result.versions[proposal.id]
            wanted |= {f"refs/tags/{tag}": self.result.commits[proposal.id] for tag in proposal.tags}
            wanted |= {f"refs/heads/{version.head}": commits[version.id] for version in proposal.versions}
            if proposal.number:
                wanted[f"refs/heads/{proposal.head}"] = self.result.commits[proposal.id]
        gone = [
            ref for ref in self.published if ref not in wanted and ref.startswith(("refs/heads/", "refs/tags/"))
        ]
        changed = [f"+{commit}:{ref}" for ref, commit in wanted.items() if self.published.get(ref) != commit]
        if changed or gone:
            deleted = [f":{ref}" for ref in gone]
            self.push(f"branches and tags: push {len(changed)}, delete {len(gone)}", *changed, *deleted)

    def releases(self):
        current = {release["tag_name"]: release for release in self.every("releases")}
        releases = render_releases(self.law)
        for name, tag, notes in releases:
            old = current.pop(tag, None)
            if old is None:
                latest = "true" if tag == latest_release(self.law) else "false"
                data = {"tag_name": tag, "name": name, "body": notes, "make_latest": latest}
                self.change(f"release {tag}: create", "POST", "releases", data)
            elif not same(old["name"], name) or not same(old["body"], notes):
                self.change(f"release {tag}: edit", "PATCH", f"releases/{old['id']}", {"name": name, "body": notes})
            for asset in (old or {}).get("assets", []):
                self.change(f"release {tag}: delete {asset['name']}", "DELETE", f"releases/assets/{asset['id']}")
        for release in current.values():
            self.change(f"release {release['tag_name']}: delete", "DELETE", f"releases/{release['id']}")

    def verify(self):
        """Compare the states and commits on GitHub, which can take a while."""
        for _ in range(20):
            wrong = []
            for pull in self.github.every("pulls?state=all"):
                proposal = self.law.pull_requests[pull["number"] - 1]
                state = "merged" if pull["merged_at"] else "draft" if pull["draft"] else pull["state"]
                if state != proposal.state or pull["head"]["sha"] != self.result.commits[proposal.id]:
                    wrong.append(f"#{pull['number']} is {state}, not {proposal.state}")
            refs = self.remote_refs()
            wrong += [
                f"{name} is behind" for name, commit in self.result.branches.items()
                if refs.get(f"refs/heads/{name}") != commit
            ]
            if not wrong:
                return
            time.sleep(3)
        raise RuntimeError(", ".join(wrong))


def publish(law, result, github=None, remote="", dry=False):
    """Returns the changes that were made, or that a dry run would make."""
    remote = remote or f"https://github.com/{law.repository.name}.git"
    publisher = Publisher(law, result, github or GitHub(law.repository.name), remote, dry)
    publisher.publish()
    return publisher.changes


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("law", help="for example, laws/uy-constitucion")
    parser.add_argument("--dry-run", action="store_true", help="say what would change, without changing it")
    args = parser.parse_args()
    try:
        law = load(args.law)
        with tempfile.TemporaryDirectory() as directory:
            changes = publish(law, build(law, directory), dry=args.dry_run)
    except LawError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(2)
    if not changes:
        print("Up to date.")
    elif args.dry_run:
        print(f"{len(changes)} changes to publish.")
        sys.exit(1)
    print(f"https://github.com/{law.repository.name}")


if __name__ == "__main__":
    main()
