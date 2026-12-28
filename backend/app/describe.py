"""Describes tables in plain English for the data panel."""

from app.agent.words import to_words
from app.db import TableInfo

MAX_NAMED_COLUMNS = 4

# The sample music store. The keys are the table names in Chinook.
SAMPLE_TABLES = {
    "Album": "Music albums, each with its title and artist.",
    "Artist": "The bands and musicians whose music is sold.",
    "Customer": "The people who buy music, with their contact details and country.",
    "Employee": "The store's staff, their jobs and who they report to.",
    "Genre": "Music styles, such as Rock, Jazz and Classical.",
    "Invoice": "One row for each purchase: who bought, when, where and the total.",
    "InvoiceLine": "The tracks in each purchase, with their price and quantity.",
    "MediaType": "File formats that tracks are sold in, such as MPEG audio.",
    "Playlist": "Named lists of tracks.",
    "PlaylistTrack": "Shows which tracks are in which playlist.",
    "Track": "Every song: its album, genre, composer, length and price.",
}


def describe_table(table: TableInfo) -> str:
    """Say in one or two sentences what a table contains."""
    if table.name in SAMPLE_TABLES:
        return SAMPLE_TABLES[table.name]
    names = [to_words(name) for name in table.columns]
    shown, hidden = names[:MAX_NAMED_COLUMNS], len(names[MAX_NAMED_COLUMNS:])
    if hidden:
        shown.append(f"{hidden} more {'column' if hidden == 1 else 'columns'}")
    listed = " and ".join(filter(None, [", ".join(shown[:-1]), shown[-1]]))
    return f"A file you uploaded. Each row has {listed}."
