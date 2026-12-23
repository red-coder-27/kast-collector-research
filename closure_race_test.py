
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import collector


def run_race(submission_first):
    original_db_path = collector.DB_PATH

    with tempfile.TemporaryDirectory() as temp_dir:
        collector.DB_PATH = Path(temp_dir) / "race_test.db"

        try:
            collector.initialize_database()

            election_id = "race-election"
            voter_jid = "alice@kde.org"

            collector.start_election(election_id)
            collector.register_voter(election_id, voter_jid)

            start_barrier = threading.Barrier(2)

            def submit():
                start_barrier.wait()

                try:
                    return collector.submit_ballot(
                        election_id,
                        voter_jid,
                        "race-ballot-001",
                        '{"encrypted_vote": "race_ciphertext"}',
                    )
                except Exception as error:
                    return f"REJECTED: {error}"

            def close():
                start_barrier.wait()

                try:
                    collector.close_election(election_id)
                    return "ELECTION CLOSED"
                except Exception as error:
                    return f"CLOSE FAILED: {error}"

            with ThreadPoolExecutor(max_workers=2) as executor:
                submit_future = executor.submit(submit)
                close_future = executor.submit(close)

                submission_result = submit_future.result()
                closure_result = close_future.result()

            with collector.get_connection() as connection:
                election_status = connection.execute(
                    "SELECT status FROM elections WHERE election_id = ?",
                    (election_id,),
                ).fetchone()["status"]

                ballot_count = connection.execute(
                    "SELECT COUNT(*) FROM ballots WHERE election_id = ?",
                    (election_id,),
                ).fetchone()[0]

            print("Submission:", submission_result)
            print("Closure:", closure_result)
            print("Election status:", election_status)
            print("Stored ballots:", ballot_count)

            assert election_status == "CLOSED"
            assert ballot_count in (0, 1)

            if ballot_count == 1:
                print("Result: Submission committed before closure.")
            else:
                print("Result: Closure happened before submission.")

            print("Race test completed successfully.")

        finally:
            collector.DB_PATH = original_db_path


if __name__ == "__main__":
    print("Testing concurrent ballot submission and election closure")
    run_race(submission_first=True)
