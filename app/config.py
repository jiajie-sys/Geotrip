"""Project paths and runtime constants.

All paths are anchored to the repository so GeoTrip can start from any working
directory (local terminal, IDE, Docker, or test runner).
"""
from __future__ import annotations

import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
BUSINESS_DATABASE_PATH = DATA_DIR / "geotrip.db"
CHECKPOINT_DATABASE_PATH = DATA_DIR / "agent_checkpoints.sqlite"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
PLACES_PATH = DATA_DIR / "places" / "attractions.json"
FAISS_INDEX_PATH = DATA_DIR / "faiss.index"
FAISS_DOCUMENTS_PATH = DATA_DIR / "faiss_chunks.json"

MAX_GRAPH_REVISIONS = 2
DEFAULT_USER_ID = "local-user"

# Restrict checkpoint deserialization to safe built-in/message types.
os.environ.setdefault("LANGGRAPH_STRICT_MSGPACK", "true")

