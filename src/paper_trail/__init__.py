"""Long-term memory for a personal assistant, in one SQLite file."""
from paper_trail.diary import Diary
from paper_trail.memories import TYPES, Memories


class Memory(Diary, Memories):
    pass


__all__ = ["Memory", "TYPES"]
