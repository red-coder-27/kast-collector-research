
import tempfile
import sqlite3
from pathlib import Path

import collector


def setup_election(election_id):
    collector.initialize_database()
    collector.start_election(election_id)
    collector.register_voter(election_id, "alice@kde.org")


def get_state(election_id):
    with collector.get_connection() as connection:
        status = connection.execute(
            "SELECT status FROM elections WHERE election_id = ?",
            (election_id,),
        ).fetchone()["status"]

        count = connection.execute(
            "SELECT COUNT(*) FROM ballots WHERE election_id = ?",
            (election_id,),
        ).fetchone()[0]

    return status, count


def submission_first():
    print("\nSCENARIO A: Submission before closure")

    election_id = "submission-first"

    setup_election(election_id)

    receipt = collector.submit_ballot(
        election_id,
        "alice@kde.org",
        "ballot-A",
        '{"vote": "encrypted_A"}',
    )

    collector.close_election(election_id)

    status, count = get_state(election_id)

    print("Submission:", receipt)
    print("Election status:", status)
    print("Stored ballots:", count)

    assert status == "CLOSED"
    assert count == 1

    print("PASS: Previously accepted ballot remains stored.")


def closure_first():
    print("\nSCENARIO B: Closure before submission")

    election_id = "closure-first"

    setup_election(election_id)

    collector.close_election(election_id)

    try:
        collector.submit_ballot(
            election_id,
            "alice@kde.org",
            "ballot-B",
            '{"vote": "encrypted_B"}',
        )
    except (ValueError, sqlite3.DatabaseError) as error:
        print("Expected rejection:", error)
    else:
        raise AssertionError("Submission should have been rejected!")

    status, count = get_state(election_id)

    print("Election status:", status)
    print("Stored ballots:", count)

    assert status == "CLOSED"
    assert count == 0

    print("PASS: New ballot rejected after closure.")


def main():
    original_db_path = collector.DB_PATH

    with tempfile.TemporaryDirectory() as temp_dir:
        collector.DB_PATH = Path(temp_dir) / "closure_order_test.db"

        try:
            submission_first()
            closure_first()

            print("\n================================")
            print("ALL CLOSURE ORDER TESTS PASSED")
            print("================================")

        finally:
            collector.DB_PATH = original_db_path


if __name__ == "__main__":
    main()
