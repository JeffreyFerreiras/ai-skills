import importlib.util
import subprocess
import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), REPOSITORY_ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def design_graph_paths():
    bundler = load_script("bundle-design-graph")
    roots = ["shared/design-graph", *(f"skills/{skill}" for skill in bundler.SKILLS)]
    return {f"{root}/{resource.as_posix()}" for root in roots for resource in bundler.RESOURCES}


def video_guidance_paths():
    bundler = load_script("bundle-video-guidance")
    paths = set()
    for package, resources in bundler.BUNDLES.items():
        for name in resources:
            if name.endswith(".png"):
                continue
            directory = "assets" if name == "Production.md" or name.startswith("cover-references/") else (
                "scripts" if name.endswith(".py") else "references")
            paths.update({f"shared/video-production/{name}", f"{package}/{directory}/{name}"})
    return paths


class BundleLineEndingTests(unittest.TestCase):
    def test_bundled_text_is_checked_out_with_lf(self):
        paths = sorted(design_graph_paths() | video_guidance_paths())
        output = subprocess.run(["git", "check-attr", "eol", "--", *paths], cwd=REPOSITORY_ROOT,
                                capture_output=True, text=True, check=True).stdout
        unpinned = [line for line in output.splitlines() if not line.endswith(": eol: lf")]
        self.assertEqual([], unpinned)
        self.assertEqual(len(paths), len(output.splitlines()))


if __name__ == "__main__":
    unittest.main()
