"""Unit tests for seasonal main-league ZIP loading (numpy/pandas required).
Run inside the image: python -m unittest tests/test_data_zip.py
"""
import tempfile
import unittest
import zipfile
from pathlib import Path

from app.data import _season_from_zip, finalise, load_matches

MAIN_HEADER = "Div,Date,HomeTeam,AwayTeam,FTHG,FTAG,B365H,B365D,B365A\n"
SMALL_HEADER = "Home,Away,HG,AG,Date,League,Country,Season\n"


def main_csv(year):
    lines = []
    for i in range(60):
        day, month = 1 + (i % 28), (8 if i < 30 else 9)
        hg, ag = i % 3, (i + 1) % 2
        lines.append(f"E0,{day:02d}/{month:02d}/{year},Team {i % 10},Team {(i + 3) % 10},"
                     f"{hg},{ag},2.00,3.20,4.00")
    lines.append(f"E0,01/10/{year},Team A,Team B,,,2.10,3.10,3.80")  # unplayed
    return MAIN_HEADER + "\n".join(lines) + "\n"


def small_csv():
    lines = []
    for i in range(110):
        day, month = 1 + (i % 28), 8 + (i // 28)
        lines.append(f"Alpha {i},Beta {i},1,0,{day:02d}/{month:02d}/2012,"
                     f" Liga Test ,CountryX,2012/2013")
    return SMALL_HEADER + "\n".join(lines) + "\n"


class SeasonalZipTests(unittest.TestCase):
    def test_season_labels(self):
        self.assertEqual(_season_from_zip("09-10.zip"), "2009/2010")
        self.assertEqual(_season_from_zip("25-26.zip"), "2025/2026")
        self.assertEqual(_season_from_zip("notes.zip"), "")

    def test_zips_and_plain_csv_load_together(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "SMALL.csv").write_text(small_csv(), encoding="utf-8-sig")
            with zipfile.ZipFile(root / "09-10.zip", "w") as z:
                z.writestr("E0.csv", main_csv(2009).encode("utf-8-sig"))  # BOM tolerated
            with zipfile.ZipFile(root / "10-11.zip", "w") as z:
                z.writestr("E0.csv", main_csv(2010).encode("utf-8"))
            df = load_matches(d, verbose=False)

        divs = set(df.Div)
        self.assertIn("E0", divs)
        self.assertIn("SMALL:Liga Test", divs)
        e0 = df[df.Div == "E0"]
        self.assertEqual(set(e0.Season), {"2009/2010", "2010/2011"})
        self.assertEqual(len(e0), 120)  # 60 played per season; unplayed rows dropped
        self.assertTrue(e0.oH.notna().all())
        self.assertEqual(set(df[df.Div == "SMALL:Liga Test"].Season), {"2012/2013"})

    def test_reload_can_skip_static_zips(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "SMALL.csv").write_text(small_csv(), encoding="utf-8-sig")
            with zipfile.ZipFile(root / "09-10.zip", "w") as z:
                z.writestr("E0.csv", main_csv(2009).encode("utf-8-sig"))
            with zipfile.ZipFile(root / "10-11.zip", "w") as z:
                z.writestr("E0.csv", main_csv(2010).encode("utf-8"))
            full = load_matches(d, verbose=False)
            static = full[~full.Div.str.contains(":", regex=False)].copy()
            fresh = load_matches(d, verbose=False, include_zips=False)
            reloaded = finalise([static, fresh])

        self.assertEqual(set(reloaded.Div), {"E0", "SMALL:Liga Test"})
        self.assertEqual(len(reloaded), len(full))


if __name__ == "__main__":
    unittest.main()
