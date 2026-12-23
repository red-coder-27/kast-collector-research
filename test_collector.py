
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

import collector


class CollectorTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.test_database = Path(self.temp_dir.name) / "test_collector.db"

        self.database_patcher = patch.object(
            collector, "DB_PATH", self.test_database
        )
        self.database_patcher.start()

        collector.initialize_database()
        collector.start_election("election-001")

        collector.register_voter("election-001", "alice@kde.org")
        collector.register_voter("election-001", "bob@kde.org")

    def tearDown(self):
        self.database_patcher.stop()
        self.temp_dir.cleanup()

    def get_ballot_count(self):
        with collector.get_connection() as connection:
            return connection.execute(
                "SELECT COUNT(*) FROM ballots"
            ).fetchone()[0]

    def submit_alice_ballot(self, ballot_id, payload):
        return collector.submit_ballot(
            "election-001",
            "alice@kde.org",
            ballot_id,
            payload
        )

    # TEST 1: First submission succeeds.
    def test_first_submission(self):
        result = self.submit_alice_ballot(
            "ballot-alice-001",
            '{"vote": "option-a"}'
        )

        self.assertEqual(result["status"], "ACCEPTED")
        self.assertEqual(result["ballot_id"], "ballot-alice-001")
        self.assertEqual(self.get_ballot_count(), 1)

    # TEST 2: Identical retry returns the same receipt.
    def test_identical_retry(self):
        first = self.submit_alice_ballot(
            "ballot-alice-001",
            '{"vote": "option-a"}'
        )

        second = self.submit_alice_ballot(
            "ballot-alice-001",
            '{"vote": "option-a"}'
        )

        self.assertEqual(first, second)
        self.assertEqual(self.get_ballot_count(), 1)

    # TEST 3: Different second ballot is rejected.
    def test_different_second_ballot_rejected(self):
        self.submit_alice_ballot(
            "ballot-alice-001",
            '{"vote": "option-a"}'
        )

        with self.assertRaises(ValueError):
            self.submit_alice_ballot(
                "ballot-alice-002",
                '{"vote": "option-b"}'
            )

        self.assertEqual(self.get_ballot_count(), 1)

    # TEST 4: Unregistered voter is rejected.
    def test_unregistered_voter_rejected(self):
        with self.assertRaises(ValueError):
            collector.submit_ballot(
                "election-001",
                "unknown@kde.org",
                "ballot-unknown-001",
                '{"vote": "option-a"}'
            )

        self.assertEqual(self.get_ballot_count(), 0)

    # TEST 5: Identical retry works after election closure.
    def test_retry_after_election_closure(self):
        first = self.submit_alice_ballot(
            "ballot-alice-001",
            '{"vote": "option-a"}'
        )

        collector.close_election("election-001")

        retry = self.submit_alice_ballot(
            "ballot-alice-001",
            '{"vote": "option-a"}'
        )

        self.assertEqual(first, retry)
        self.assertEqual(self.get_ballot_count(), 1)

    # TEST 6: New submission after closure is rejected.
    def test_new_submission_after_closure_rejected(self):
        collector.close_election("election-001")

        with self.assertRaises(ValueError):
            self.submit_alice_ballot(
                "ballot-alice-001",
                '{"vote": "option-a"}'
            )

        self.assertEqual(self.get_ballot_count(), 0)

    # TEST 7: Voter status changes after submission.
    def test_voter_status_updated(self):
        self.submit_alice_ballot(
            "ballot-alice-001",
            '{"vote": "option-a"}'
        )

        with collector.get_connection() as connection:
            voter = connection.execute(
                """
                SELECT has_voted
                FROM voters
                WHERE election_id = ? AND voter_jid = ?
                """,
                ("election-001", "alice@kde.org")
            ).fetchone()

        self.assertEqual(voter["has_voted"], 1)

    # TEST 8: Only one ballot is stored per voter.
    def test_only_one_ballot_stored(self):
        self.submit_alice_ballot(
            "ballot-alice-001",
            '{"vote": "option-a"}'
        )

        with self.assertRaises(ValueError):
            self.submit_alice_ballot(
                "ballot-alice-002",
                '{"vote": "option-b"}'
            )

        self.assertEqual(self.get_ballot_count(), 1)

    # TEST 9: Two identical requests arrive simultaneously.
    def test_concurrent_identical_submissions(self):
        barrier = Barrier(2)

        def submit():
            barrier.wait()

            return self.submit_alice_ballot(
                "ballot-alice-001",
                '{"vote": "option-a"}'
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(submit),
                executor.submit(submit)
            ]

            results = [future.result(timeout=15) for future in futures]

        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]["status"], "ACCEPTED")
        self.assertEqual(self.get_ballot_count(), 1)

    # TEST 10: Two different ballots arrive simultaneously.
    def test_concurrent_different_submissions(self):
        barrier = Barrier(2)

        def submit(ballot_id, payload):
            barrier.wait()

            try:
                result = self.submit_alice_ballot(ballot_id, payload)
                return ("ACCEPTED", result)
            except ValueError as error:
                return ("REJECTED", str(error))

        with ThreadPoolExecutor(max_workers=2) as executor:
            future_one = executor.submit(
                submit,
                "ballot-alice-001",
                '{"vote": "option-a"}'
            )

            future_two = executor.submit(
                submit,
                "ballot-alice-002",
                '{"vote": "option-b"}'
            )

            results = [
                future_one.result(timeout=15),
                future_two.result(timeout=15)
            ]

        accepted = [
            result for result in results
            if result[0] == "ACCEPTED"
        ]

        rejected = [
            result for result in results
            if result[0] == "REJECTED"
        ]

        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(rejected), 1)
        self.assertEqual(self.get_ballot_count(), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
