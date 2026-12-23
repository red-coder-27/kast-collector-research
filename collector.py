
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "collector.db"


def get_connection():
    connection = sqlite3.connect(DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_database():
    with get_connection() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS elections (
                election_id TEXT PRIMARY KEY,
                status TEXT NOT NULL CHECK(status IN ('OPEN', 'CLOSED')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS voters (
                election_id TEXT NOT NULL,
                voter_jid TEXT NOT NULL,
                has_voted INTEGER NOT NULL DEFAULT 0 CHECK(has_voted IN (0, 1)),
                PRIMARY KEY (election_id, voter_jid),
                FOREIGN KEY (election_id) REFERENCES elections(election_id)
            );

            CREATE TABLE IF NOT EXISTS ballots (
                ballot_id TEXT PRIMARY KEY,
                election_id TEXT NOT NULL,
                voter_jid TEXT NOT NULL,
                encrypted_ballot TEXT NOT NULL,
                accepted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (election_id, voter_jid),
                FOREIGN KEY (election_id, voter_jid)
                    REFERENCES voters(election_id, voter_jid)
            );
        """)


def start_election(election_id):
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO elections (election_id, status) VALUES (?, 'OPEN')",
            (election_id,)
        )


def close_election(election_id):
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE elections
            SET status = 'CLOSED'
            WHERE election_id = ? AND status = 'OPEN'
            """,
            (election_id,)
        )

        if cursor.rowcount == 0:
            raise ValueError("Election does not exist or is already closed.")


def register_voter(election_id, voter_jid):
    with get_connection() as connection:
        election = connection.execute(
            "SELECT status FROM elections WHERE election_id = ?",
            (election_id,)
        ).fetchone()

        if election is None:
            raise ValueError("Election does not exist.")

        if election["status"] != "OPEN":
            raise ValueError("Cannot register voters after election closure.")

        connection.execute(
            """
            INSERT INTO voters (election_id, voter_jid)
            VALUES (?, ?)
            """,
            (election_id, voter_jid)
        )


def submit_ballot(election_id, voter_jid, ballot_id, encrypted_ballot):
    values = (election_id, voter_jid, ballot_id, encrypted_ballot)

    if not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError("All submission fields must be non-empty strings.")

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        voter = connection.execute(
            """
            SELECT has_voted
            FROM voters
            WHERE election_id = ? AND voter_jid = ?
            """,
            (election_id, voter_jid)
        ).fetchone()

        if voter is None:
            raise ValueError("Voter is not registered for this election.")

        existing = connection.execute(
            """
            SELECT ballot_id, encrypted_ballot, accepted_at
            FROM ballots
            WHERE election_id = ? AND voter_jid = ?
            """,
            (election_id, voter_jid)
        ).fetchone()

        # Return exactly the same receipt for an identical retry.
        if existing is not None:
            if (
                existing["ballot_id"] == ballot_id
                and existing["encrypted_ballot"] == encrypted_ballot
            ):
                return {
                    "status": "ACCEPTED",
                    "ballot_id": existing["ballot_id"],
                    "accepted_at": existing["accepted_at"]
                }

            raise ValueError("Voter has already submitted a different ballot.")

        election = connection.execute(
            "SELECT status FROM elections WHERE election_id = ?",
            (election_id,)
        ).fetchone()

        if election is None:
            raise ValueError("Election does not exist.")

        if election["status"] != "OPEN":
            raise ValueError("Election is closed. New ballots are not accepted.")

        if voter["has_voted"]:
            raise ValueError("Voter has already voted.")

        cursor = connection.execute(
            """
            INSERT INTO ballots (
                ballot_id, election_id, voter_jid, encrypted_ballot
            )
            VALUES (?, ?, ?, ?)
            """,
            (ballot_id, election_id, voter_jid, encrypted_ballot)
        )

        connection.execute(
            """
            UPDATE voters
            SET has_voted = 1
            WHERE election_id = ? AND voter_jid = ?
            """,
            (election_id, voter_jid)
        )

        accepted_at = connection.execute(
            """
            SELECT accepted_at FROM ballots WHERE ballot_id = ?
            """,
            (ballot_id,)
        ).fetchone()["accepted_at"]

        return {
            "status": "ACCEPTED",
            "ballot_id": ballot_id,
            "accepted_at": accepted_at
        }


def display_elections():
    with get_connection() as connection:
        for row in connection.execute("SELECT * FROM elections"):
            print(dict(row))


def display_voters(election_id):
    with get_connection() as connection:
        for row in connection.execute(
            "SELECT * FROM voters WHERE election_id = ?", (election_id,)
        ):
            print(dict(row))


def display_ballots(election_id):
    with get_connection() as connection:
        for row in connection.execute(
            "SELECT * FROM ballots WHERE election_id = ?", (election_id,)
        ):
            print(dict(row))


if __name__ == "__main__":
    initialize_database()

    try:
        start_election("election-001")
    except sqlite3.IntegrityError:
        print("Election already exists.")

    display_elections()
    display_voters("election-001")
    display_ballots("election-001")
