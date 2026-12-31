import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from private_credit.evaluation.cli_scenarios import environment, serve
from private_credit.evaluation.scenarios import SCENARIOS, stored


class CliScenariosTest(unittest.TestCase):
    def test_the_tool_server_answers_from_a_scenario_database(self):
        scenario = next(s for s in json.loads(SCENARIOS.read_text()) if s["id"] == 14)
        requests = [
            {"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list"},
            {
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "loan_history",
                    "arguments": {"cik": "9000001", "company_key": "dravik foods"},
                },
            },
        ]
        with tempfile.TemporaryDirectory() as folder:
            current, _ = stored(scenario, folder)
            out = io.StringIO()
            sent = io.StringIO(
                "".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests)
            )
            with patch("sys.stdin", sent), redirect_stdout(out):
                serve(str(current.path))
        _, listed, called = (json.loads(line)["result"] for line in out.getvalue().splitlines())
        self.assertIn("loan_history", [t["name"] for t in listed["tools"]])
        [loan] = json.loads(called["content"][0]["text"])["loans"]
        self.assertEqual([q["mark"] for q in loan["quarters"]], [98.0, 94.0, 88.0, 77.0])

    def test_api_keys_are_not_passed_to_claude(self):
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test", "CLAUDE_CODE_SIMPLE": "1"}):
            env = environment()
        self.assertNotIn("ANTHROPIC_API_KEY", env)
        self.assertNotIn("CLAUDE_CODE_SIMPLE", env)


if __name__ == "__main__":
    unittest.main()
