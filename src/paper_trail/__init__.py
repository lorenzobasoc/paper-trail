"""Long-term memory for a personal assistant, in one SQLite file."""
from paper_trail.context import Context
from paper_trail.diary import Diary
from paper_trail.extract import Ask, Extract
from paper_trail.folders import ROOT, Folders, fts_query
from paper_trail.forget import Forget
from paper_trail.html import Html
from paper_trail.memories import TYPES


class Memory(Diary, Extract, Forget, Context, Html):
    pass


__all__ = ["Ask", "Memory", "ROOT", "TYPES", "fts_query"]
