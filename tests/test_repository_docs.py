from pathlib import Path
import re
import unittest
from urllib.parse import unquote


ROOT = Path(__file__).parents[1]
LINK = re.compile(r"!?\[[^]]*\]\(([^)]+)\)")


class RepositoryDocumentationTests(unittest.TestCase):
    def test_local_markdown_links_resolve_in_a_fresh_clone(self):
        failures = []
        for document in sorted(ROOT.rglob("*.md")):
            relative = document.relative_to(ROOT)
            if relative.parts[0] in {".venv", "data", "datasets", "artifacts", "Archive", "Submission", "Local"}:
                continue
            for target in LINK.findall(document.read_text(errors="replace")):
                target = target.strip().strip("<>")
                if target.startswith(("http://", "https://", "mailto:", "#")):
                    continue
                path = unquote(target.split("#", 1)[0])
                if path and not (document.parent / path).resolve().exists():
                    failures.append(f"{relative}: {target}")
        self.assertEqual(failures, [], "Broken local Markdown links:\n" + "\n".join(failures))


if __name__ == "__main__":
    unittest.main()
