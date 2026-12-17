import json, pathlib, re, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "energy_analytics"
sys.path.insert(0, str(ROOT))
import const


class ConstTests(unittest.TestCase):
    def test_version_igual_ao_manifest(self):
        self.assertEqual(const.VERSION, json.loads((ROOT / "manifest.json").read_text())["version"])

    def test_pyproject_na_mesma_versao(self):
        txt = (ROOT.parents[1] / "pyproject.toml").read_text()
        m = re.search(r'(?ms)^\[project\].*?^version\s*=\s*"([^"]+)"', txt)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), const.VERSION)

    def test_teto_do_planner_cobre_um_ano(self):
        self.assertEqual(const.PLANNER_MAX_DAYS, 366)

    def test_handler_usa_o_teto_do_planner(self):
        src = (ROOT / "websocket.py").read_text()
        self.assertIn("ndays > PLANNER_MAX_DAYS", src)


if __name__ == "__main__":
    unittest.main()
