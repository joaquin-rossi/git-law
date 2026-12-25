import subprocess
import tempfile
import unittest
from pathlib import Path

from gitlaw.build import build
from gitlaw.law import load
from gitlaw.publish import render_body, render_releases, render_reviews

LAWS = sorted((Path(__file__).parent.parent / "laws").iterdir())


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
        integrated = [result.commits[id] for id in law.order if law.proposals[id].integrated]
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


if __name__ == "__main__":
    unittest.main()
