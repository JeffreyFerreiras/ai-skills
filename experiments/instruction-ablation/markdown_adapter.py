"""Inside the candidate sandbox, emit only the candidate's observed link errors."""

import importlib.util
import json
from pathlib import Path


def main():
    spec = importlib.util.spec_from_file_location("candidate", "/work/candidate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    print(json.dumps({fixture.name: module.check_links(fixture, [fixture / "input.md"])
                      for fixture in sorted(Path("/work/cases").iterdir())}))


if __name__ == "__main__":
    main()
