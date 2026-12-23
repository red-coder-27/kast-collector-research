import sqlite3
from pathlib import Path


# ==================================================
# DATABASE CONFIGURATION
# ==================================================

DB_PATH = Path(__file__).parent / "collector.db"


def get_connection():
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


# ==================================================
# DATABASE INITIALIZATION
# ==================================================

def initialize_database():
    with get_connection() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS elections (
                election_id TEXT PRIMARY KEY,
                status TEXT NOT NULL
                    CHECK (status IN ('OPEN', 'CLOSED')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS voters (
                election_id TEXT NOT NULL,
                voter_jid TEXT NOT NULL,
                has_voted INTEGER NOT NULL DEFAULT 0
                    CHECK (has_voted IN (0, 1)),

                PRIMARY KEY (election_id, voter_jid),

                FOREIGN KEY (election_id)
                    REFERENCES elections(election_id)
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


# ==================================================
# ELECTION MANAGEMENT
# ==================================================

def start_election(election_id):
    with get_connection() as connection:
        connection.execute(
            """
            INSERT INTO elections (election_id, status)
            VALUES (?, 'OPEN')
            """,
            (election_id,)
        )

    return True


def close_election(election_id):
    with get_connection() as connection:
        cursor = connection.execute(
            """
            UPDATE elections
            SET status = 'CLOSED'
            WHERE election_id = ?
              AND status = 'OPEN'
            """,
            (election_id,)
        )

        if cursor.rowcount != 1:
            raise ValueError("Election does not exist or is already closed.")

    return True


# ==================================================
# VOTER REGISTRATION
# ==================================================

def register_voter(election_id, voter_jid):
    with get_connection() as connection:

        election = connection.execute(
            """
            SELECT status
            FROM elections
            WHERE election_id = ?
            """,
            (election_id,)
        ).fetchone()

        if election is None:
            raise ValueError("Election does not exist.")

        if election["status"] != "OPEN":
            raise ValueError("Election is not open.")

        connection.execute(
            """
            INSERT INTO voters (election_id, voter_jid)
            VALUES (?, ?)
            """,
            (election_id, voter_jid)
        )

    return True


# ==================================================
# BALLOT SUBMISSION
# ==================================================

def submit_ballot(election_id, voter_jid, ballot_id, encrypted_ballot):

    if not all(isinstance(value, str) and value.strip() for value in (
        election_id, voter_jid, ballot_id, encrypted_ballot
    )):
        raise ValueError("All submission fields must be non-empty strings.")

    with get_connection() as connection:

        # Acquire write reservation before checking state.
        connection.execute("BEGIN IMMEDIATE")

        # Check election status.
        election = connection.execute(
            """
            SELECT status
            FROM elections
            WHERE election_id = ?
            """,
            (election_id,)
        ).fetchone()

        if election is None:
            raise ValueError("Election does not exist.")

        if election["status"] != "OPEN":
            raise ValueError("Election is not open.")

        # Check voter registration.
        voter = connection.execute(
            """
            SELECT has_voted
            FROM voters
            WHERE election_id = ?
              AND voter_jid = ?
            """,
            (election_id, voter_jid)
        ).fetchone()

        if voter is None:
            raise ValueError("Voter is not registered.")

        # Check for an existing submission.
        existing_ballot = connection.execute(
            """
            SELECT ballot_id, encrypted_ballot, accepted_at
            FROM ballots
            WHERE election_id = ?
              AND voter_jid = ?
            """,
            (election_id, voter_jid)
        ).fetchone()

        if existing_ballot is not None:

            # Return the original receipt for an identical retry.
            if (
                existing_ballot["ballot_id"] == ballot_id
                and existing_ballot["encrypted_ballot"] == encrypted_ballot
            ):
                return {
                    "status": "ACCEPTED",
                    "ballot_id": existing_ballot["ballot_id"],
                    "accepted_at": existing_ballot["accepted_at"]
                }

            raise ValueError(
                "Voter has already submitted a different ballot."
            )

        if voter["has_voted"]:
            raise ValueError(
                "Voter status indicates an existing submission."
            )

        # Insert encrypted ballot.
        connection.execute(
            """
            INSERT INTO ballots (
                ballot_id,
                election_id,
                voter_jid,
                encrypted_ballot
            )
            VALUES (?, ?, ?, ?)
            """,
            (ballot_id, election_id, voter_jid, encrypted_ballot)
        )

        # Update voter status in the same transaction.
        cursor = connection.execute(
            """
            UPDATE voters
            SET has_voted = 1
            WHERE election_id = ?
              AND voter_jid = ?
              AND has_voted = 0
            """,
            (election_id, voter_jid)
        )

        if cursor.rowcount != 1:
            raise ValueError("Could not update voter status.")

        accepted_at = connection.execute(
            """
            SELECT accepted_at
            FROM ballots
            WHERE ballot_id = ?
            """,
            (ballot_id,)
        ).fetchone()["accepted_at"]

        return {
            "status": "ACCEPTED",
            "ballot_id": ballot_id,
            "accepted_at": accepted_at
        }


# ==================================================
# DISPLAY FUNCTIONS
# ==================================================

def display_election(election_id):
    with get_connection() as connection:
        election = connection.execute(
            """
            SELECT *
            FROM elections
            WHERE election_id = ?
            """,
            (election_id,)
        ).fetchone()

        if election is None:
            print("Election not found.")
            return

        print("\nELECTION DETAILS")
        print("----------------")
        print("Election ID:", election["election_id"])
        print("Status:", election["status"])
        print("Created At:", election["created_at"])


def display_voters(election_id):
    with get_connection() as connection:
        voters = connection.execute(
            """
            SELECT *
            FROM voters
            WHERE election_id = ?
            """,
            (election_id,)
        ).fetchall()

        print("\nREGISTERED VOTERS")
        print("-----------------")

        for voter in voters:
            print(
                f"JID: {voter['voter_jid']} | "
                f"Has Voted: {bool(voter['has_voted'])}"
            )

        print("Total voters:", len(voters))


def display_ballots(election_id):
    with get_connection() as connection:
        ballots = connection.execute(
            """
            SELECT ballot_id, election_id, voter_jid, accepted_at
            FROM ballots
            WHERE election_id = ?
            """,
            (election_id,)
        ).fetchall()

        print("\nACCEPTED BALLOTS")
        print("----------------")

        for ballot in ballots:
            print(dict(ballot))

        print("Total accepted ballots:", len(ballots))


# ==================================================
# MAIN PROGRAM
# ==================================================

def main():
    initialize_database()

    print("Collector database initialized.")

    election_id = "election-001"

    try:
        start_election(election_id)
        print("Election created.")

    except sqlite3.IntegrityError:
        print("Election already exists.")

    # Register voters if they are not already registered.
    for voter_jid in ["alice@kde.org", "bob@kde.org"]:
        try:
            register_voter(election_id, voter_jid)
            print(f"Registered: {voter_jid}")

        except sqlite3.IntegrityError:
            print(f"Already registered: {voter_jid}")

        except ValueError as error:
            print(error)

    display_election(election_id)
    display_voters(election_id)
    display_ballots(election_id)


if __name__ == "__main__":
    main()
