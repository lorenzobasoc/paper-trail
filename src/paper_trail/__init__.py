"""Long-term memory for a personal assistant, in one SQLite file."""
from paper_trail.context import Context
from paper_trail.diary import Diary
from paper_trail.folders import ROOT, Folders, fts_query
from paper_trail.forget import Forget
from paper_trail.html import Html
from paper_trail.memories import TYPES, Memories


class Memory(Diary, Memories, Forget, Context, Html):
    pass


__all__ = ["Memory", "ROOT", "TYPES", "fts_query"]
