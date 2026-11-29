import unittest
from tennisstats_source import parse_board_html, is_deciding_set_started, is_confirmed_finished

FIXTURE = """
<html><body>
<script type="application/ld+json">
{"@context":"https://schema.org","@type":"SportsEvent","name":"Nicolas Villalon Valdes vs Benjamin Perez Mora","startDate":"2026-11-29T12:00","competitor":[{"@type":"Person","name":"Nicolas Villalon Valdes"},{"@type":"Person","name":"Benjamin Perez Mora"}],"superEvent":{"@type":"SportsEvent","name":"Temuco"},"sport":"Tennis"}
</script>
<div class="league-panel">
  <div><a class="tournament-link" href="/tournaments/men/Chile/temuco/Challenger-Singles/">Temuco - Challenger - Singles</a></div>
  <div class="flex">
    <div class="match-time-col"><span class="match-status--live">LIVE</span></div>
    <div>
      <div class="match-player-row"><span class="truncate">Nicolas Villalon Valdes</span><span>1</span></div>
      <div class="match-player-row"><span class="truncate">Benjamin Perez Mora</span><span>1</span></div>
      <div class="set-scores"><span>(4-6)</span><span>(6-3)</span><span>(5-3)</span></div>
    </div>
    <div class="match-action-col"><a href="/h2h/N-Villalon-B-Perez-Mora-127923-4745/">H2H</a></div>
  </div>
</div>
</body></html>
"""


class TennisStatsSourceTests(unittest.TestCase):
    def test_extracts_canonical_event_identity_and_score(self):
        matches = parse_board_html(FIXTURE)
        self.assertEqual(len(matches), 1)
        match = matches[0]
        self.assertEqual(match.player_ids, ("127923", "4745"))
        self.assertEqual(match.match_date, "2026-11-29")
        self.assertEqual(match.status, "live")
        self.assertEqual(match.sets, (1, 1))
        self.assertEqual(len(match.set_scores), 3)
        self.assertIn("/tournaments/men/Chile/temuco/Challenger-Singles", match.event_key)

    def test_unknown_format_never_triggers_alert(self):
        match = parse_board_html(FIXTURE)[0]
        self.assertEqual(match.match_format, "unknown")
        self.assertFalse(is_deciding_set_started(match))

    def test_finished_requires_finished_status_and_final_score(self):
        match = parse_board_html(FIXTURE)[0]
        self.assertFalse(is_confirmed_finished(match))


if __name__ == "__main__":
    unittest.main()
