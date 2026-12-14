"""Long-term memory for a personal assistant, in one SQLite file."""
from paper_trail.diary import Diary


class Memory(Diary):
    pass


__all__ = ["Memory"]
