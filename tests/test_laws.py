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

from gitlaw.build import build
from gitlaw.dates import parse
from gitlaw.law import LawError, Loader, load
from gitlaw.publish import publish, render_body, render_releases, render_reviews, render_title

from .fake_github import FakeGitHub, Interrupted

HERE = Path(__file__).parent
EXAMPLE = HERE / "laws" / "club-rules"
LAWS = [*sorted((HERE.parent / "laws").iterdir()), EXAMPLE]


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
        # One commit in main for each integrated proposal, and no merges.
        integrated = [result.commits[id] for id in law.history if law.proposals[id].state == "merged"]
        self.assertEqual(git(result.path, "rev-list", "--reverse", "main").split(), integrated)
        self.assertEqual(git(result.path, "rev-list", "--all", "--merges"), "")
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
            publish(law, result, whole, whole.remote)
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
            self.assertEqual([head for head, _ in whole.comments[1]], whole.pulls[0]["heads"][:2])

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
