import unittest
import json
from datetime import date
from pathlib import Path
from audit_submitted_batches import audit_batch
def sample_batch():
    return {"batch_id":"test-batch","expected_total":3,"entries":[
        {"id":1,"player_a":"Player A","player_b":"Player B","scheduled_date":"2026-12-03","result_status":"verified_completed"},
        {"id":2,"player_a":"Player C","player_b":"Player D","scheduled_date":"2026-12-04","result_status":"result_unverified"},
        {"id":3,"player_a":"Player E","player_b":"Player F","scheduled_date":"2026-12-05","result_status":"result_unverified"}]}
class SubmittedBatchAuditTests(unittest.TestCase):
    def test_separates_past_today_and_future_dates(self):
        r=audit_batch(sample_batch(),date(2026,12,4)); self.assertEqual((r["past_dates"],r["today_time_unknown"],r["future_dates"]),(1,1,1)); self.assertEqual((r["verified_completed"],r["unresolved_results"]),(1,2))
    def test_duplicate_ids_are_rejected(self):
        b=sample_batch(); b["entries"][1]["id"]=1
        with self.assertRaisesRegex(ValueError,"Duplicate submitted match IDs"): audit_batch(b,date(2026,12,4))
    def test_duplicate_pair_in_reverse_order_is_rejected(self):
        b=sample_batch(); b["entries"][1]["player_a"]="Player B"; b["entries"][1]["player_b"]="Player A"
        with self.assertRaisesRegex(ValueError,"Duplicate player pair"): audit_batch(b,date(2026,12,4))
    def test_expected_total_must_match(self):
        b=sample_batch(); b["expected_total"]=4
        with self.assertRaisesRegex(ValueError,"expected_total"): audit_batch(b,date(2026,12,4))
    def test_unknown_result_status_fails_closed(self):
        b=sample_batch(); b["entries"][0]["result_status"]="probably_finished"
        with self.assertRaisesRegex(ValueError,"Invalid result_status"): audit_batch(b,date(2026,12,4))
    def test_invalid_date_fails_closed(self):
        b=sample_batch(); b["entries"][0]["scheduled_date"]="not-a-date"
        with self.assertRaisesRegex(ValueError,"Invalid scheduled_date"): audit_batch(b,date(2026,12,4))

    def test_preserved_december_batch_has_no_future_dates_on_december_four(self):
        batch = json.loads(Path("audits/submitted_batches.json").read_text(encoding="utf-8"))
        report = audit_batch(batch, date(2026, 12, 4))
        self.assertEqual(report["total"], 12)
        self.assertEqual(report["future_dates"], 0)
        self.assertEqual(report["past_dates"], 12)
        self.assertEqual(report["verified_completed"], 9)
        self.assertEqual(report["unresolved_results"], 3)

if __name__=="__main__": unittest.main()
