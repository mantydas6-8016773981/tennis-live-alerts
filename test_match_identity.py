import unittest

from match_identity import merge_new_matches, pair_key, same_match, parse_rows, same_tournament


class MatchIdentityTests(unittest.TestCase):
    def test_appends_unique_pair_and_preserves_existing_order(self):
        existing = [
            "Bruno Oliveira | Sergio Luis Hernandez R",
            "Castaneda Jairo | Alexander Bernard",
        ]
        incoming = ["Player Alpha | Player Beta"]
        kept, added, duplicates = merge_new_matches(existing, incoming)
        self.assertEqual([row["line"] for row in kept], existing)
        self.assertEqual([row["line"] for row in added], incoming)
        self.assertEqual(duplicates, 0)

    def test_skips_reversed_duplicate_of_existing_pair(self):
        existing = ["Bruno Oliveira | Sergio Luis Hernandez R"]
        incoming = ["Sergio Luis Hernandez R | Bruno Oliveira"]
        kept, added, duplicates = merge_new_matches(existing, incoming)
        self.assertEqual(len(kept), 1)
        self.assertEqual(added, [])
        self.assertEqual(duplicates, 1)

    def test_skips_explicit_alias_duplicate(self):
        existing = ["Bruno Oliveira | Sergio Luis Hernandez R"]
        incoming = ["Sergio Luis Hernandez Ramirez | B. Oliveira"]
        kept, added, duplicates = merge_new_matches(existing, incoming)
        self.assertEqual(len(kept), 1)
        self.assertEqual(added, [])
        self.assertEqual(duplicates, 1)

    def test_skips_duplicate_repeated_inside_incoming_batch(self):
        incoming = [
            "Player Alpha | Player Beta",
            "Player Beta | Player Alpha",
        ]
        kept, added, duplicates = merge_new_matches([], incoming)
        self.assertEqual(kept, [])
        self.assertEqual(len(added), 1)
        self.assertEqual(duplicates, 1)

    def test_rejects_malformed_row_without_merging(self):
        with self.assertRaises(ValueError):
            merge_new_matches(["Player One | Player Two"], ["Malformed row"])

    def test_rejects_duplicate_master_rows(self):
        with self.assertRaises(ValueError):
            merge_new_matches(
                ["Player One | Player Two", "Player Two | Player One"],
                ["Player Three | Player Four"],
            )

    def test_conservative_name_matching_handles_diacritics_initials_and_truncation(self):
        from match_identity import names_compatible, pairs_compatible
        self.assertTrue(names_compatible("Joao Fonseca", "João Fonseca"))
        self.assertTrue(names_compatible("M. Braun", "Mathys Braun"))
        self.assertTrue(names_compatible("Paulo Andre Saraiva Dos", "Paulo Andre Saraiva Dos Santos"))
        self.assertTrue(names_compatible("Teodor Pieleanu Rares", "Rares Teodor Pieleanu"))
        self.assertTrue(pairs_compatible("M. Braun", "Player Two", "Player Two", "Mathys Braun"))

    def test_name_matching_does_not_match_on_surname_alone(self):
        from match_identity import names_compatible
        self.assertFalse(names_compatible("Alex Smith", "Jordan Smith"))
        self.assertFalse(names_compatible("A. Smith", "Jordan Smith"))

    def test_cross_source_identity_is_order_independent(self):
        self.assertTrue(same_match(
            "Bruno Oliveira", "Sergio Luis Hernandez R",
            "Sergio Luis Hernandez Ramirez", "B. Oliveira",
        ))
        self.assertIsNotNone(pair_key("Player One", "Player Two"))

    def test_provider_name_order_and_abbreviation_aliases(self):
        self.assertTrue(same_match(
            "Rares Teodor Pieleanu", "Joshua Charlton",
            "Teodor Pieleanu Rares", "Joshua Charlton",
        ))
        self.assertTrue(same_match(
            "Mathys Braun", "Jack Loge", "M. Braun", "Jack Loge",
        ))
        self.assertTrue(same_match(
            "Radu Mihai Papoe", "Sergey Fomin", "Mihai Papoe Radu", "Sergey Fomin",
        ))
        self.assertTrue(same_match(
            "Darya Khamutsianskaya", "Jessika Ponchet",
            "Daria Khomutsianskaya", "Jessika Ponchet",
        ))
        self.assertTrue(same_match(
            "Maxim Zhukov", "Filippo Francesco Garbe",
            "Maxim Zhukov", "Francesco Garbero Filippo",
        ))
        self.assertTrue(same_match(
            "Alec Beckley", "Faris Zakaria",
            "Alec Beckley", "Fares Zakaria",
        ))
        self.assertTrue(same_match(
            "Juan Cruz Martin Manzan", "Mees Rottgering",
            "Cruz Martin Manzano Juan", "Mees Rottgering",
        ))
        self.assertTrue(same_match(
            "Alvaro Guillen Meza", "Stefan Horia Haita",
            "Alvaro Guillen Meza", "Horia Haita Stefan",
        ))

    def test_verified_tennisstats247_abbreviations_and_name_order(self):
        self.assertTrue(same_match(
            "Michal Milko", "Matthew William Donald",
            "M. Milko", "Matthew Donald",
        ))
        self.assertTrue(same_match(
            "Carlos Maria Zarate", "Matt Kuhar",
            "Maria Zarate Carlos", "Matt Kuhar",
        ))

    def test_villalon_provider_abbreviations_match_master_names(self):
        self.assertTrue(same_match(
            "Nicolas Villalon Valdes", "Benjamin Perez Mora",
            "Villalon, N", "Mora, Benjamin Perez",
        ))
        self.assertEqual(
            pair_key("Nicolas Villalon Valdes", "Benjamin Perez Mora"),
            pair_key("Villalon, N", "Mora, Benjamin Perez"),
        )

    def test_parses_tournament_sections_and_three_column_rows(self):
        rows = parse_rows([
            "=== ITF M25 Antalya ===",
            "Player One | Player Two",
            "ATP Challenger Temuco | Player Three | Player Four",
        ])
        self.assertEqual(rows[0]["tournament"], "ITF M25 Antalya")
        self.assertEqual(rows[1]["tournament"], "ATP Challenger Temuco")

    def test_known_tournament_aliases_update_existing_row_instead_of_duplicating(self):
        existing, additions, duplicates = merge_new_matches(
            ["=== Angers ===", "Manon Leonard | Teodora Kostovic"],
            ["=== Open In Arte Angers Loire ===", "Manon Leonard | Teodora Kostovic"],
        )
        self.assertEqual(additions, [])
        self.assertEqual(duplicates, 1)
        self.assertEqual(len(existing), 1)
        self.assertEqual(existing[0]["tournament"], "Open In Arte Angers Loire")
        self.assertTrue(same_tournament("Angers", "Open In Arte Angers Loire"))

    def test_skyfair247_feed_tournament_labels_match_master_watchlist(self):
        aliases = [
            ("Hersonissos 5 Challenger", "Hersonissos Challenger 2026"),
            ("Chisinau 2 Challenger", "Chisinau Challenger 2026"),
            ("Soma Bay 2 Challenger", "Soma Bay Challenger 2026"),
            ("Open In Arte Angers Loire", "WTA Angers 2026"),
            ("Trnava Challenger", "Trnava Challenger 2026"),
            ("Temuco Challenger", "Temuco Challenger 2026"),
            ("Quito Open", "WTA Quito 2026"),
            ("Bogota Challenger", "Bogota Challenger 2026"),
        ]
        for master_tournament, feed_tournament in aliases:
            with self.subTest(feed_tournament=feed_tournament):
                self.assertTrue(same_tournament(master_tournament, feed_tournament))

    def test_skyfair247_truncated_player_name_matches_master(self):
        self.assertTrue(same_match(
            "Ryan Dickerson", "Paulo Andre Saraiva Dos Santos",
            "Ryan Dickerson", "Paulo Andre Saraiva Dos",
        ))

    def test_same_player_pair_can_exist_in_different_tournaments(self):
        rows = parse_rows([
            "ITF M25 Antalya | Player One | Player Two",
            "ATP Challenger Temuco | Player One | Player Two",
        ])
        self.assertEqual(len(rows), 2)
        with self.assertRaises(ValueError):
            parse_rows([
                "ITF M25 Antalya | Player One | Player Two",
                "ITF M25 Antalya | Player Two | Player One",
            ])

    def test_tournament_match_is_conservative(self):
        self.assertTrue(same_tournament("ITF M25 Antalya", "ITF M25 Antalya"))
        self.assertTrue(same_tournament("M25 Antalya", "ITF M25 Antalya"))
        self.assertFalse(same_tournament("Antalya", "ITF M25 Antalya"))
        self.assertFalse(same_tournament("Antalya", "Temuco"))
        self.assertFalse(same_tournament("ITF M25 Antalya", ""))


class ExactIdentityTests(unittest.TestCase):
    def test_exact_identity_requires_full_canonical_names(self):
        from match_identity import pairs_exact, same_tournament_exact
        self.assertTrue(pairs_exact("Player One", "Player Two", "Player Two", "Player One"))
        self.assertFalse(pairs_exact("P. One", "Player Two", "Player One", "Player Two"))
        self.assertTrue(same_tournament_exact("Angers", "Open In Arte Angers Loire"))
        self.assertFalse(same_tournament_exact("M25 Antalya", "ITF M25 Antalya"))


if __name__ == "__main__":
    unittest.main()
