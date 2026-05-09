import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
CHECK_MEMORY_PATH = ROOT / "scripts" / "check_memory_setup.py"


def load_memory_validator():
    spec = importlib.util.spec_from_file_location("check_memory_setup_under_test", CHECK_MEMORY_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MemorySetupValidatorTest(unittest.TestCase):
    def test_required_files_include_claude_and_video_factory_handoff(self):
        validator = load_memory_validator()

        self.assertIn("CLAUDE.md", validator.REQUIRED_FILES)
        self.assertIn("VIDEO_FACTORY_HANDOFF.md", validator.REQUIRED_FILES)

    def test_agents_contract_requires_full_memory_read_order(self):
        validator = load_memory_validator()

        self.assertIn("`CLAUDE.md`", validator.AGENTS_REQUIRED_REFERENCES)
        self.assertIn("`VIDEO_FACTORY_HANDOFF.md`", validator.AGENTS_REQUIRED_REFERENCES)


if __name__ == "__main__":
    unittest.main()
