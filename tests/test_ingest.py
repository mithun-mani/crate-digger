import json
import tempfile
import unittest
from pathlib import Path

from crate_digger import db, ingest, normalize, synth


def play(**changes):
    record = synth._record(synth.END, 200_000, track="What You Know",
                           artist="Two Door Cinema Club", album="Tourist History")
    record.update(changes)
    return record


class NormalizeTests(unittest.TestCase):
    def test_strips_editions(self):
        for name in ("Rumours (Remastered 2011)", "Rumours - 2004 Remaster",
                     "Rumours (Deluxe Edition)", "Rumours [Expanded Version]"):
            self.assertEqual(normalize.key(name), "rumours", name)

    def test_keeps_meaningful_parentheses(self):
        self.assertEqual(normalize.key("Exit Music (For a Film)"), "exit music for a film")

    def test_symbol_only_names_keep_a_key(self):
        self.assertNotEqual(normalize.key("( )"), normalize.key("+"))


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.conn = db.connect(":memory:")

    def write(self, name, records):
        Path(self.folder.name, name).write_text(json.dumps(records), encoding="utf-8")

    def test_newer_export_album_field(self):
        raw = play()
        raw["master_metadata_album_album_name"] = raw.pop("master_metadata_album_name")
        row, reason = ingest.clean_play(raw)
        self.assertEqual((reason, row["album"]), ("kept", "Tourist History"))

    def test_folder_names_with_spaces_and_nesting(self):
        with tempfile.TemporaryDirectory() as folder:
            nested = Path(folder, "My Data", "Spotify Extended Streaming History")
            nested.mkdir(parents=True)
            (nested / "Streaming_History_Audio_2020.json").write_text("[]")
            found = ingest.history_files(f' "{Path(folder, "My Data")}" ')
            self.assertEqual(len(found), 1)

    def test_filters_and_start_time(self):
        self.write("Streaming_History_Audio_2026.json", [
            play(),
            play(ms_played=10_000),
            play(master_metadata_track_name=None, episode_name="Ep"),
            play(skipped=None, ms_played=45_000),
        ])
        self.write("Streaming_History_Video_2026.json", [play()])
        stats = ingest.ingest_folder(self.conn, self.folder.name)
        self.assertEqual(stats["kept"], 2)
        self.assertEqual(stats["too_short"], 1)
        self.assertEqual(stats["podcast_or_no_metadata"], 1)
        row = self.conn.execute("SELECT * FROM plays WHERE ms_played = 200000").fetchone()
        self.assertEqual(row["ended_at"] - row["started_at"], 200)

    def test_sensitive_fields_never_stored(self):
        self.write("Streaming_History_Audio_2026.json", [play()])
        ingest.ingest_folder(self.conn, self.folder.name)
        dump = "\n".join(self.conn.iterdump())
        for secret in ("sample_user_123", "192.0.2.1", "Windows 10", "user_agent"):
            self.assertNotIn(secret, dump)

    def test_reimport_is_idempotent(self):
        self.write("Streaming_History_Audio_2026.json", [play()])
        ingest.ingest_folder(self.conn, self.folder.name)
        self.assertEqual(ingest.ingest_folder(self.conn, self.folder.name)["duplicate"], 1)

    def test_empty_folder_is_an_error(self):
        with self.assertRaises(FileNotFoundError):
            ingest.ingest_folder(self.conn, self.folder.name)

    def test_synthetic_data_has_the_export_schema(self):
        synth.write_history(self.folder.name, plays=800)
        stats = ingest.ingest_folder(self.conn, self.folder.name)
        self.assertGreater(stats["kept"], 500)
        self.assertGreater(stats["podcast_or_no_metadata"], 0)


if __name__ == "__main__":
    unittest.main()
