"""AI Downloads Folder Organizer.

Reads the text of PDF and TXT files, asks an AI model (or offline rules) for a clear
file name and a folder, shows every proposed change for approval, applies only the
approved moves, and keeps a log so the whole batch can be undone.
"""

__version__ = "1.1.0"

__all__ = ["__version__"]
