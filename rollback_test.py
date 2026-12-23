
import tempfile
import sqlite3
from pathlib import Path

import collector


def run_rollback_test():
    original_db_path = collector.DB_PATH

    with tempfile.TemporaryDirectory() as temp_dir:
        collector.DB_PATH = Path(temp_dir) / "rollback_test.db"

        try:
            collector.initialize_database()

            election_id = "rollback-election"
            voter_jid = "alice@kde.org"

            collector.start_election(election_id)
            collector.register_voter(election_id, voter_jid)

            # Inject a database failure when the voter status is updated.
            with collector.get_connection() as connection:
                connection.execute(
                    """
                    CREATE TRIGGER fail_voter_update
                    BEFORE UPDATE OF has_voted ON voters
                    BEGIN
                        SELECT RAISE(ABORT, 'Simulated voter update failure');
                    END;
                    """
                )

            print("1. Submitting ballot with injected database failure")

            try:
                collector.submit_ballot(
                    election_id,
                    voter_jid,
                    "rollback-ballot-001",
                    '{"encrypted_vote": "rollback_ciphertext"}',
                )
            except sqlite3.DatabaseError as error:
                print("   Expected database error:", error)
            else:
                raise AssertionError("Expected database failure did not occur")

            print("\n2. Checking database state")

            with collector.get_connection() as connection:
                ballot_count = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM ballots
                    WHERE election_id = ?
                    """,
                    (election_id,),
                ).fetchone()[0]

                voter = connection.execute(
                    """
                    SELECT has_voted
                    FROM voters
                    WHERE election_id = ? AND voter_jid = ?
                    """,
                    (election_id, voter_jid),
                ).fetchone()

            print("   Stored ballot count:", ballot_count)
            print("   Voter has_voted:", voter["has_voted"])

            assert ballot_count == 0, "Ballot was not rolled back!"
            assert voter["has_voted"] == 0, "Voter state was not rolled back!"

            print("\n3. Removing injected failure")

            with collector.get_connection() as connection:
                connection.execute("DROP TRIGGER fail_voter_update")

            print("\n4. Retrying ballot submission")

            receipt = collector.submit_ballot(
                election_id,
                voter_jid,
                "rollback-ballot-001",
                '{"encrypted_vote": "rollback_ciphertext"}',
            )

            print("   Submission receipt:", receipt)

            with collector.get_connection() as connection:
                final_count = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM ballots
                    WHERE election_id = ?
                    """,
                    (election_id,),
                ).fetchone()[0]

            assert final_count == 1

            print("\nSUCCESS: Transaction rollback verified.")
            print("A failed submission left no partial database state.")
            print("A subsequent retry succeeded.")

        finally:
            collector.DB_PATH = original_db_path


if __name__ == "__main__":
    run_rollback_test()
