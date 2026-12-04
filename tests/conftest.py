import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
os.environ.setdefault("LLM_PROVIDERS", "none")
os.environ.pop("NVIDIA_API_KEY", None)
os.environ.setdefault("APPROVERS", "tester:test-token")
