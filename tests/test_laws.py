import contextlib
import datetime
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from gitlaw.build import build, main
from gitlaw.dates import parse
from gitlaw.law import LawError, Loader, load
from gitlaw.publish import Forbidden, publish, render_body, render_releases, render_reviews, render_title

from .fake_github import FakeGitHub, Interrupted

HERE = Path(__file__).parent
EXAMPLE = HERE / "laws" / "club-rules"
CLUBS = HERE / "laws" / "two-clubs"
LAWS = [*sorted((HERE.parent / "laws").iterdir()), EXAMPLE, CLUBS]


def git(path, *args):
    return subprocess.run(["git", "-C", path, *args], capture_output=True, text=True, check=True).stdout


class LawTest(unittest.TestCase):
    def test_every_law(self):
        for path in LAWS:
            with self.subTest(law=path.name), tempfile.TemporaryDirectory() as directory:
                law = load(path)
                first = build(law, f"{directory}/first")
                self.assertEqual(first.commits, build(law, f"{directory}/second").commits)
                self.check_history(law, first)
                self.check_text(law)

    def check_history(self, law, result):
        # One commit in its branch for each integrated proposal, and no merges but the declared ones.
        for branch in result.branches:
            integrated = [result.commits[id] for id in law.line(branch)]
            self.assertEqual(git(result.path, "rev-list", "--reverse", "--first-parent", branch).split(), integrated)
        merges = {commit for id, proposal in law.proposals.items() if proposal.merges
                  for commit in (result.commits[id], result.heads[id])}
        self.assertEqual(set(git(result.path, "rev-list", "--all", "--merges").split()), merges)
        # Nothing about the machine that built it.
        for email in git(result.path, "log", "--all", "--format=%ae%n%ce").split():
            self.assertTrue(email.endswith(f"@{law.email_domain}"), email)

    def check_text(self, law):
        for proposal in law.pull_requests:
            texts = [render_body(law, proposal), *render_reviews(law, proposal)]
            self.assertFalse([text for text in texts if "{" in text], proposal.id)
        self.assertTrue(all(notes for _, _, notes in render_releases(law)))

    def test_example(self):
        """A law with its own procedures, votes, values and wording."""
        with tempfile.TemporaryDirectory() as directory:
            law = load(EXAMPLE)
            result = build(law, f"{directory}/repo")
            fees = law.proposals["2003-fees"]
            self.assertEqual((str(fees.decided), fees.committer), ("2003-05-06", "Assembly"))
            self.assertEqual(render_title(law, fees), "Motion: Charge fees")
            self.assertEqual(render_body(law, fees), "Members pay. Stopped by #3.")
            self.assertEqual(render_reviews(law, fees), [
                "The board recommended charge twenty coins.",
                "The assembly passed it with 66.7% of the votes. The club had 1,200 members.",
            ])
            self.assertEqual(render_reviews(law, law.proposals["2006-fees-again"]), ["Ordered by the President."])
            message = git(result.path, "log", "-1", "--format=%B", "motion/2003-fees").strip()
            self.assertEqual(message, "\n".join([
                "Charge fees",
                "",
                "Room: Library",
                "Co-authored-by: Grace <grace@club.invalid>",
            ]))
            self.assertEqual(git(result.path, "ls-tree", "--name-only", "main").split(), [
                "README.md", "guests.md", "hours.md", "rules.md",
            ])

    def test_versions(self):
        """A branch shows every version, and main gets one commit."""
        with tempfile.TemporaryDirectory() as directory:
            result = build(load(EXAMPLE), f"{directory}/repo")
            show = lambda commit, file: git(result.path, "show", f"{commit}:{file}")
            head, merged = result.heads["2003-fees"], result.commits["2003-fees"]
            subjects = git(result.path, "log", "--reverse", "--format=%an: %s", head).splitlines()
            self.assertEqual(subjects, ["Ada: First rules", "Board: Charge twenty coins", "Ada: Charge fees"])
            self.assertEqual(show("motion/2003-fees@board", "fees.md"), "Twenty coins.\n")
            self.assertEqual(show(head, "fees.md"), show(merged, "fees.md"))
            self.assertEqual(git(result.path, "rev-list", "--count", merged).strip(), "2")

    def test_stages(self):
        """A stage is opened with its motion, and merged when it takes effect."""
        with tempfile.TemporaryDirectory() as directory:
            law = load(EXAMPLE)
            result = build(law, f"{directory}/repo")
            self.assertEqual(law.history[-4:], ["2008-hours", "2009-guests", "2008-hours-sunday", "2010-clocks"])
            opened = git(result.path, "rev-parse", f"{result.heads['2008-hours-sunday']}^").strip()
            self.assertEqual(opened, result.commits["2008-hours"])
            dates = git(result.path, "log", "-1", "--format=%as %cs", "main").strip()
            self.assertEqual(dates, "2008-02-01 2010-01-01")
            self.assertEqual(
                render_reviews(law, law.proposals["2010-clocks"]),
                ["Approved in #6 (2009-03-01). It takes effect on 2050-01-01."],
            )

    def test_branches(self):
        """A club splits, each side changes on its own, and they come together."""
        with tempfile.TemporaryDirectory() as directory:
            law = load(CLUBS)
            result = build(law, f"{directory}/repo")
            show = lambda commit: git(result.path, "ls-tree", "--name-only", commit).split()
            parents = lambda id: git(result.path, "log", "-1", "--format=%P", result.commits[id]).split()
            commits = result.commits
            self.assertEqual(result.branches, {"south": commits["1990-union"], "north": commits["1971-tea"]})
            self.assertEqual(parents("1971-tea"), [commits["1960-fees"]])
            self.assertEqual(show("north"), ["README.md", "fees.md", "rules.md", "tea.md"])
            # The text comes from the branch that receives, plus what the union says.
            self.assertEqual(parents("1980-union"), [commits["1972-clocks"], commits["1971-tea"]])
            self.assertEqual(show(commits["1980-union"]), show(commits["1972-clocks"]))
            self.assertEqual(parents("1990-union"), [commits["1972-clocks"], commits["1971-tea"]])
            self.assertEqual(git(result.path, "show", "south:tea.md"), "At four.\n")
            self.assertEqual([(tag, notes) for _, tag, notes in render_releases(law)], [
                ("v1950", "Since the start."),
                ("north-1971", "- Charge fees\n- Serve tea\nSince v1950."),
                ("v1972", "- Charge fees\n- Use clocks\nSince v1950."),
                ("v1990", "- Unite the clubs again\nSince v1972."),
            ])

    def test_command(self):
        """The command says where each branch ends."""
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()) as output, \
                mock.patch("sys.argv", ["build", str(CLUBS), f"{directory}/repo"]):
            main()
            ends = [git(f"{directory}/repo", "rev-parse", name).strip() for name in ("south", "north")]
        self.assertEqual(output.getvalue(), f"7 commits, south is {ends[0]}, north is {ends[1]}\n")

    def test_wrong_branches(self):
        for file, old, new, error in [
            ("law.yaml", "north:", "south:", "is the main branch"),
            ("law.yaml", "north:", "motion:", "is also a procedure"),
            ("law.yaml", "from: 1960-fees", "from: 1980-union", "from needs a merged proposal"),
            ("law.yaml", "from: 1960-fees", "from: 1971-tea", "starts nowhere"),
            ("law.yaml", "from: 1960-fees", "from: 1972-clocks", "north starts later"),
            ("proposals/1971-tea/proposal.yaml", "branch: north", "branch: west", "unknown branch west"),
            ("proposals/1990-union/proposal.yaml", "[north]", "[south]", "merges needs other branches"),
            ("proposals/1995-hours/proposal.yaml", "base: 1990-union", "base: 1971-tea", "is not in south"),
            ("proposals/1995-hours/proposal.yaml", "base: 1990-union", "base: 1990-union\nmerges: [north]", "nothing to merge"),
        ]:
            with self.subTest(new), tempfile.TemporaryDirectory() as directory:
                path = Path(directory, "law")
                shutil.copytree(CLUBS, path)
                text = (path / file).read_text()
                self.assertIn(old, text)
                (path / file).write_text(text.replace(old, new))
                with self.assertRaisesRegex(LawError, error):
                    build(load(path), f"{directory}/repo")

    def test_publish_branches(self):
        """Each pull request goes to its branch, and none of them is rewritten."""
        with tempfile.TemporaryDirectory() as directory, mock.patch("gitlaw.publish.PAUSE", 0), \
                mock.patch("gitlaw.publish.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            path, github, count = Path(directory, "law"), FakeGitHub(f"{directory}/github", "south"), 0
            shutil.copytree(CLUBS, path)

            def run(target):
                nonlocal count
                count += 1
                law = load(path)
                result = build(law, f"{directory}/{count}")
                planned = publish(law, result, target, target.remote, dry=True)
                self.assertEqual(publish(law, result, target, target.remote), planned)
                self.assertEqual(publish(law, result, target, target.remote, dry=True), [])
                return result

            run(github)
            self.assertEqual([pull["base"]["ref"] for pull in github.pulls], ["south", "north", "south", "south", "south", "south"])
            self.assertEqual(
                [github.state(pull) for pull in github.pulls], ["merged", "merged", "merged", "closed", "merged", "draft"]
            )
            self.assertEqual(github.merges, [1, 2, 3, 5])
            self.assertEqual(set(github.protection), {"south", "north"})
            self.assertEqual([r["tag_name"] for r in github.releases if r["make_latest"] == "true"], ["v1990"])

            broken, writes = FakeGitHub(f"{directory}/broken", "south"), 0
            law = load(path)
            result = build(law, f"{directory}/broken-repo")
            while True:
                broken.budget = 1
                try:
                    publish(law, result, broken, broken.remote)
                    break
                except Interrupted:
                    writes += 1
                    self.assertLess(writes, 200)
            self.assertEqual(broken.snapshot(), github.snapshot())

            def edit(file, old, new):
                text = (path / file).read_text()
                self.assertIn(old, text)
                (path / file).write_text(text.replace(old, new))

            # North goes on after the union, and a new branch leaves it. Another union waits as a draft.
            for id, extra in {
                "1996-cake": "branch: north\nstate: merged",
                "1997-union": "merges: [north]\nstate: draft\nbase: 1990-union",
                "1998-music": "state: merged",
                "1999-songs": "branch: islands\nstate: merged",
            }.items():
                shutil.copytree(path / "proposals/1995-hours", path / "proposals" / id)
                (path / "proposals" / id / "files/hours.md").rename(path / "proposals" / id / f"files/{id}.md")
                edit(f"proposals/{id}/proposal.yaml", "state: draft\nbase: 1990-union", extra)
                edit("law.yaml", "milestones:", f"  - {id}\nmilestones:")
            edit("law.yaml", "    north:", "    islands:\n      from: 1996-cake\n    north:")
            run(github)
            self.assertEqual(github.merges[4:], [7, 9, 10])
            self.assertIn("islands", github.protection)

            # The draft passes after a later pull request.
            edit("proposals/1997-union/proposal.yaml", "state: draft\nbase: 1990-union", "state: merged\nmerge_after: 1998-music")
            result = run(github)
            self.assertEqual(github.merges[-1], 8)
            self.assertEqual(
                git(result.path, "log", "-1", "--format=%P", "south").split(),
                [result.commits["1998-music"], result.commits["1996-cake"]],
            )
            new = FakeGitHub(f"{directory}/new", "south")
            run(new)
            self.assertEqual(github.snapshot(), new.snapshot())

            # What is already in any branch cannot change, and neither can the branches.
            refs, writes = github.snapshot(), github.writes
            for file, old, new, error in [
                ("proposals/1971-tea/files/tea.md", "five", "six", "1971-tea would rewrite north"),
                ("proposals/1999-songs/proposal.yaml", "branch: islands", "branch: north", "islands has 5 commits, but the law only 4"),
                ("law.yaml", "from: 1996-cake", "from: 1960-fees", "would rewrite islands"),
            ]:
                text = (path / file).read_text()
                edit(file, old, new)
                with self.subTest(error), self.assertRaisesRegex(LawError, error):
                    run(github)
                (path / file).write_text(text)
            self.assertEqual((github.snapshot(), github.writes), (refs, writes))

    def test_dates(self):
        for value, exact, year in [
            (datetime.date(2004, 10, 31), True, 2004), (1140, False, 1140), ("0533", False, 533),
            ("1140-05", False, 1140), ("1140~", False, 1140), ("0449/0451", False, 449), ("-0450?", False, -450),
        ]:
            date = parse(value)
            self.assertEqual((date.exact, date.year, str(date)), (exact, year, str(value)))
        for value in ["2004-13", "2003-02-29", "31/10/2004", "0451/0449", "140", "circa 1140"]:
            with self.subTest(value), self.assertRaises(ValueError):
                parse(value)
        law = load(EXAMPLE)
        self.assertIn("Decided: around 1950\n", law.render("commit.txt", proposal=law.root, coauthors=[], commits={}) + "\n")
        for value, text in [
            ("2004-10-31", "2004-10-31"), ("1140-05~", "around 1140-05"), ("0533", "533"), ("-0450", "451 BC"),
            ("1140%", "around 1140, uncertain"), ("0449/0451", "between 449 and 451"),
        ]:
            self.assertEqual(parse(value).describe(law.dates), text)
        self.assertEqual(yaml.load("0533", Loader), "0533")

    def test_publish(self):
        """Publish to an imitation of GitHub, interrupting it after everything it creates."""
        with tempfile.TemporaryDirectory() as directory, mock.patch("gitlaw.publish.PAUSE", 0), \
                mock.patch("gitlaw.publish.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            law = load(EXAMPLE)
            result = build(law, f"{directory}/repo")
            whole = FakeGitHub(f"{directory}/whole")
            planned = publish(law, result, whole, whole.remote, dry=True)
            self.assertEqual((whole.writes, whole.git("for-each-ref").stdout), (0, ""))
            self.assertEqual(publish(law, result, whole, whole.remote), planned)
            self.assertEqual(publish(law, result, whole, whole.remote, dry=True), [])
            states = ["merged", "draft", "merged", "merged", "merged", "merged", "open"]
            self.assertEqual([whole.state(pull) for pull in whole.pulls], states)
            # The second stage was open, on its own, while the next motion was merged.
            self.assertEqual(whole.merges, [1, 3, 4, 6, 5])
            self.assertEqual(whole.pulls[0]["heads"], [
                result.versions["2003-fees"]["board"], result.heads["2003-fees"], result.commits["2003-fees"],
            ])
            self.assertEqual(whole.pulls[4]["heads"], [
                result.heads["2008-hours-sunday"], result.commits["2008-hours-sunday"],
            ])
            # Each review is posted on the version it is about.
            self.assertEqual([comment["head"] for comment in whole.comments[1]], whole.pulls[0]["heads"][:2])

            broken, writes = FakeGitHub(f"{directory}/broken"), 0
            while True:
                broken.budget = 1
                try:
                    publish(law, result, broken, broken.remote)
                    break
                except Interrupted:
                    writes += 1
                    self.assertLess(writes, 200)
            self.assertGreater(writes, 10)
            self.assertEqual(broken.snapshot(), whole.snapshot())

    def test_update(self):
        """Updating a repository leaves it like a new one, without rewriting main."""
        with tempfile.TemporaryDirectory() as directory, mock.patch("gitlaw.publish.PAUSE", 0), \
                mock.patch("gitlaw.publish.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            path = Path(directory, "law")
            shutil.copytree(EXAMPLE, path)
            github, count = FakeGitHub(f"{directory}/github"), 0

            def edit(file, *changes):
                text = (path / file).read_text()
                for old, new in changes:
                    self.assertIn(old, text)
                    text = text.replace(old, new)
                (path / file).write_text(text)

            def run(target):
                nonlocal count
                count += 1
                law = load(path)
                result = build(law, f"{directory}/{count}")
                before = target.settings and (target.snapshot(), target.writes)
                planned = publish(law, result, target, target.remote, dry=True)
                self.assertEqual(before, target.settings and (target.snapshot(), target.writes))
                self.assertEqual(publish(law, result, target, target.remote), planned)

            def check():
                run(github)
                new = FakeGitHub(f"{directory}/new{count}")
                run(new)
                self.assertEqual(github.snapshot(), new.snapshot())

            run(github)
            github.writes = 0
            run(github)
            self.assertEqual(github.writes, 0)

            # Only texts: a description, a title, a review, a release and a milestone.
            edit("proposals/2003-fees/description.md", ("Members pay.", "All members pay."))
            edit("proposals/2003-fees/proposal.yaml", ("advice: recommended", "advice: approved"), ("Meeting of 2003", "Spring of 2003"))
            edit("proposals/2009-guests/proposal.yaml", ("Rules with guests", "Rules for guests"))
            edit("law.yaml", ("Meeting of 2003", "Spring of 2003"))
            check()

            # An open stage takes effect, and a draft is voted down.
            edit("proposals/2010-clocks/proposal.yaml", ("state: open\nbase: 2009-guests", "state: merged\nin_force: 2011-01-01"))
            edit("proposals/2005-merge/proposal.yaml", ("state: draft", "state: closed"))
            with (path / "proposals/2005-merge/proposal.yaml").open("a") as file:
                file.write("reviews: [{type: assembly, date: 2005-02-01, members: 9, votes_for: 1, votes_against: 3}]\n")
            check()
            self.assertEqual(github.state(github.pulls[6]), "merged")
            self.assertEqual(github.reopened, [])

            # The text of a closed proposal is found.
            (path / "proposals/2005-merge/files/rules.md").write_text("Two clubs, one board.\n")
            check()
            self.assertEqual(github.reopened, [2])

            # A new motion passes while an older draft waits, and then the draft does.
            shutil.copytree(path / "proposals/2010-clocks", path / "proposals/2012-tea")
            shutil.copytree(path / "proposals/2010-clocks", path / "proposals/2013-cake")
            (path / "proposals/2012-tea/files/clocks.md").rename(path / "proposals/2012-tea/files/tea.md")
            (path / "proposals/2013-cake/files/clocks.md").rename(path / "proposals/2013-cake/files/cake.md")
            (path / "proposals/2013-cake/files/README.md").write_text("# Rules of the club\n")
            edit("law.yaml", ("  - 2010-clocks\n", "  - 2010-clocks\n  - 2012-tea\n  - 2013-cake\n"))
            edit("proposals/2012-tea/proposal.yaml", ("state: merged\nin_force: 2011-01-01", "state: draft\nbase: 2010-clocks"))
            check()
            edit("proposals/2012-tea/proposal.yaml", ("state: draft\nbase: 2010-clocks", "state: merged"))
            refs, writes = github.snapshot(), github.writes
            with self.assertRaisesRegex(LawError, "2012-tea would rewrite main"):
                run(github)
            edit("proposals/2012-tea/proposal.yaml", ("state: merged", "state: merged\nmerge_after: 2013-cake"))
            self.assertEqual((github.snapshot(), github.writes), (refs, writes))
            check()
            self.assertEqual(github.merges[-2:], [9, 8])

            # What is already in main cannot change.
            refs, writes = github.snapshot(), github.writes
            (path / "proposals/2003-fees/files/fees.md").write_text("Eleven coins.\n")
            with self.assertRaisesRegex(LawError, "2003-fees would rewrite main"):
                run(github)
            self.assertEqual((github.snapshot(), github.writes), (refs, writes))

    def test_extras(self):
        """Whatever was added, edited or deleted by hand is found and undone."""
        with tempfile.TemporaryDirectory() as directory, mock.patch("gitlaw.publish.PAUSE", 0), \
                mock.patch("gitlaw.publish.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            law, github = load(EXAMPLE), FakeGitHub(f"{directory}/github")
            result = build(law, f"{directory}/repo")
            publish(law, result, github, github.remote)
            clean, main = github.snapshot(), result.branches["main"]
            extra = {"id": 1000, "body": "Hello."}
            url = "https://github.invalid/pulls/1"

            motions = {pull["number"]: pull["head"]["ref"] for pull in github.pulls}
            for what, tamper in {
                "#1: delete a comment": lambda: github.comments[1].append({**extra, "head": main}),
                "#1: edit comment 1": lambda: github.comments[1][0].update(body="Hello."),
                "#1: delete a comment on a line": lambda: github.line_comments.append({**extra, "pull_request_url": url}),
                f"commit {main[:7]}: delete a comment": lambda: github.commit_comments.append({**extra, "commit_id": main}),
                "#1: edit the text": lambda: github.pulls[0].update(title="Hello."),
                "#1: remove the assignees": lambda: github.pulls[0].update(assignees=[{"login": "someone"}]),
                "#1: labels and milestone": lambda: github.pulls[0]["labels"].append({"name": "other"}),
                "#1: lock": lambda: github.pulls[0].update(locked=False),
                "settings: protect main": lambda: github.protection.clear(),
                "settings: protect main ": lambda: github.protection["main"].update(allow_force_pushes={"enabled": True}),
                "settings: protect main  ": lambda: github.protection["main"].update(required_pull_request_reviews={}),
                "settings: delete_branch_on_merge": lambda: github.settings.update(delete_branch_on_merge=True),
                "settings: disable security updates": lambda: github.security.add("automated-security-fixes"),
                "settings: disable vulnerability alerts": lambda: github.security.add("vulnerability-alerts"),
                "settings: disable vulnerability reports": lambda: github.security.add("private-vulnerability-reporting"),
                "label other: delete": lambda: github.labels.append({"name": "other"}),
                "milestone other: delete": lambda: github.milestones.append({"number": 1000, "title": "other", "state": "open"}),
                "release other: delete": lambda: github.releases.append({**extra, "tag_name": "other", "name": "", "assets": []}),
                f"release {github.releases[0]['tag_name']}: delete a.zip":
                    lambda: github.releases[0]["assets"].append({"id": 1000, "name": "a.zip"}),
                "branches and tags: push 0, delete 1": lambda: github.git("branch", "other", main),
                "branches and tags: push 0, delete 1 ": lambda: github.git("tag", "other", main),
                "branches and tags: push 1, delete 0": lambda: github.git("branch", "-D", motions[1]),
                "branches and tags: push 1, delete 0 ": lambda: github.git("branch", "-f", motions[1], main),
                "#7: restore the branch": lambda: github.git("branch", "-D", motions[7]),
            }.items():
                with self.subTest(what):
                    tamper()
                    self.assertNotEqual(github.snapshot(), clean)
                    planned = publish(law, result, github, github.remote, dry=True)
                    self.assertIn(what.strip(), planned)
                    self.assertLessEqual(len(planned), 2)
                    self.assertEqual(publish(law, result, github, github.remote), planned)
                    self.assertEqual(github.snapshot(), clean)

            github.reviews[1] = [{"body": "Hello.", "state": "COMMENTED"}]
            with contextlib.redirect_stderr(io.StringIO()) as errors:
                self.assertEqual(publish(law, result, github, github.remote, dry=True), [])
            self.assertIn("#1 has a review added by hand", errors.getvalue())

    def test_repository(self):
        """The branch, the visibility and the rest of the settings come from law.yaml."""
        with tempfile.TemporaryDirectory() as directory, mock.patch("gitlaw.publish.PAUSE", 0), \
                mock.patch("gitlaw.publish.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            path, github = Path(directory, "law"), FakeGitHub(f"{directory}/github", "rulebook")
            shutil.copytree(EXAMPLE, path)
            original = (path / "law.yaml").read_text()

            def run(name, *changes):
                text = original
                for old, new in changes:
                    self.assertIn(old, text)
                    text = text.replace(old, new)
                (path / "law.yaml").write_text(text)
                law = load(path)
                publish(law, build(law, f"{directory}/{name}"), github, github.remote)

            private = ("  topics:", "  branch: rulebook\n  visibility: private\n  topics:")
            run("private", private)
            self.assertEqual(github.git("branch", "--list", "main").stdout, "")
            self.assertEqual(github.settings["visibility"], "private")
            self.assertEqual(github.settings["topics"], ["chess", "rules"])
            self.assertEqual(github.protection, {})

            run("public", private, ("private", "public"), ("[chess, rules]", "[chess]"), ("  homepage: https://club.invalid\n", ""))
            self.assertEqual(github.settings["visibility"], "public")
            self.assertTrue(github.protection["rulebook"]["enforce_admins"]["enabled"])
            self.assertEqual(github.settings["topics"], ["chess"])
            self.assertEqual(github.settings["homepage"], "")

            writes, settings = github.writes, dict(github.settings)
            with self.assertRaisesRegex(LawError, "cannot be renamed"):
                run("renamed", ("invented chess", "different"))
            self.assertEqual((github.writes, github.settings), (writes, settings))
            for wrong in ("visibility: secret", "branch: motion", "topics: [Chess Club]"):
                with self.assertRaisesRegex(LawError, "repository: "):
                    run("wrong", ("  topics: [chess, rules]", f"  {wrong}"))

    def test_forbidden(self):
        """A dry run goes on without the settings it cannot read, but publishing does not."""
        with tempfile.TemporaryDirectory() as directory, mock.patch("gitlaw.publish.PAUSE", 0), \
                mock.patch("gitlaw.publish.time.sleep"), contextlib.redirect_stdout(io.StringIO()):
            law, github = load(EXAMPLE), FakeGitHub(f"{directory}/github")
            result = build(law, f"{directory}/repo")
            publish(law, result, github, github.remote)
            answer = github.answer

            def refuse(method, path, data):
                if path[0] in {"actions", "vulnerability-alerts"} or path[-1] == "protection":
                    raise Forbidden("HTTP 403")
                return answer(method, path, data)

            github.answer = refuse
            with contextlib.redirect_stderr(io.StringIO()) as warnings:
                self.assertEqual(publish(law, result, github, github.remote, dry=True), [])
            self.assertEqual(warnings.getvalue().count("was not checked"), 3)
            with self.assertRaises(Forbidden):
                publish(law, result, github, github.remote)

    def test_undeclared_values(self):
        """A proposal has to fill in what its law declares, and nothing else."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "law")
            shutil.copytree(EXAMPLE, path)
            file = path / "proposals" / "2003-fees" / "proposal.yaml"
            text = file.read_text()
            for old, new in [("room: Library", "place: Library"), ("votes_against: 300", "abstained: 300"), ("type: board", "type: decree")]:
                file.write_text(text.replace(old, new))
                with self.subTest(new), self.assertRaises(LawError):
                    load(path)


if __name__ == "__main__":
    unittest.main()
