import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from gitlaw.build import build
from gitlaw.law import LawError, load
from gitlaw.publish import render_body, render_releases, render_reviews, render_title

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
        integrated = [result.commits[id] for id in law.order if law.proposals[id].state == "merged"]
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
                "The board recommended it.",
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
            self.assertEqual(git(result.path, "ls-tree", "--name-only", "main").split(), ["README.md", "rules.md"])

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
