
import tempfile
from pathlib import Path

import collector


class SimulatedAcknowledgementLoss(Exception):
    pass


def submit_and_drop_ack(server_receipts, *args):
    """
    Simulate a successful database commit followed by
    a lost acknowledgement on the network.
    """
    receipt = collector.submit_ballot(*args)

    # The server committed successfully.
    server_receipts.append(receipt)

    # The client never receives the acknowledgement.
    raise SimulatedAcknowledgementLoss(
        "Acknowledgement lost after database commit"
    )


def run_experiment():
    original_db_path = collector.DB_PATH

    with tempfile.TemporaryDirectory() as temp_dir:
        collector.DB_PATH = Path(temp_dir) / "ack_loss_test.db"

        try:
            collector.initialize_database()

            election_id = "ack-loss-election"
            voter_jid = "alice@kde.org"
            ballot_id = "ballot-001"
            encrypted_ballot = '{"encrypted_vote": "ciphertext_001"}'

            collector.start_election(election_id)
            collector.register_voter(election_id, voter_jid)

            submission = (
                election_id,
                voter_jid,
                ballot_id,
                encrypted_ballot,
            )

            server_receipts = []

            print("\n1. Initial ballot submission")

            try:
                submit_and_drop_ack(server_receipts, *submission)
            except SimulatedAcknowledgementLoss as error:
                print(f"   Client error: {error}")

            print("\n2. Client retries the same submission")

            retry_receipt = collector.submit_ballot(*submission)

            print("   Retry receipt:", retry_receipt)

            print("\n3. Verify database state")

            with collector.get_connection() as connection:
                count = connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM ballots
                    WHERE election_id = ?
                    """,
                    (election_id,),
                ).fetchone()[0]

            print("   Stored ballot count:", count)

            print("\n4. Verify idempotency")

            assert count == 1, "Duplicate ballot detected!"
            assert retry_receipt == server_receipts[0], (
                "Retry returned a different receipt!"
            )

            print("   Original and retry receipts match.")
            print("\nSUCCESS: Acknowledgement-loss recovery verified.")

        finally:
            collector.DB_PATH = original_db_path


if __name__ == "__main__":
    run_experiment()
