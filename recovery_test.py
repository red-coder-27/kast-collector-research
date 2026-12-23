
import sqlite3
import collector


def check_database():
    collector.initialize_database()

    with collector.get_connection() as connection:
        election = connection.execute(
            """
            SELECT status
            FROM elections
            WHERE election_id = ?
            """,
            ("recovery-test-001",)
        ).fetchone()

        if election is None:
            collector.start_election("recovery-test-001")
            collector.register_voter(
                "recovery-test-001",
                "alice-recovery@kde.org"
            )

    return collector.submit_ballot(
        "recovery-test-001",
        "alice-recovery@kde.org",
        "recovery-ballot-001",
        '{"encrypted_vote": "recovery_ciphertext_001"}'
    )


if __name__ == "__main__":
    result = check_database()
    print("Submission receipt:", result)

    with collector.get_connection() as connection:
        count = connection.execute(
            """
            SELECT COUNT(*)
            FROM ballots
            WHERE election_id = ?
            """,
            ("recovery-test-001",)
        ).fetchone()[0]

    print("Stored ballot count:", count)
	

