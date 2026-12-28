"""Run with python3 -I .github/test_board.py. No API credentials required."""
import runpy
import unittest
from pathlib import Path

audit = runpy.run_path(str(Path(__file__).with_name("check_backlog.py")))


class BoardTest(unittest.TestCase):
    def test_grouping(self):
        for rows, columns, count in [
            ("Status", "Priority", 0), ("Priority", "Status", 2),
            (None, "Priority", 1), ("Status", None, 1),
        ]:
            with self.subTest(rows=rows, columns=columns):
                board = {"name": "Priority board", "layout": "BOARD_LAYOUT"}
                for key, field in [("groupByFields", rows), ("verticalGroupByFields", columns)]:
                    board[key] = {"nodes": [{"name": field}] if field else []}
                project = {k: {"pageInfo": {"hasNextPage": False}, "nodes": nodes}
                           for k, nodes in [("fields", []), ("views", [board])]}
                errors = audit["differences"](project, [], True)
                self.assertEqual(sum(e.startswith("Priority board ") for e in errors), count)


if __name__ == "__main__":
    unittest.main()
