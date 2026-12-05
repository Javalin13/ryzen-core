import tempfile
import unittest
from pathlib import Path
from objective_ledger import Ledger

class LedgerTests(unittest.TestCase):
    def test_restart_and_adaptation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"ledger.sqlite"
            l=Ledger(p)
            l.record("e1","o1","s1","a"*64,"no_progress")
            l.record("e1","o1","s1","a"*64,"no_progress")
            self.assertFalse(l.advise("o1","s1")["change_strategy"])
            l.close()
            l=Ledger(p)
            l.record("e2","o1","s1","b"*64,"blocked")
            self.assertTrue(l.advise("o1","s1")["change_strategy"])
            self.assertFalse(l.advise("o2","s1")["change_strategy"])
            self.assertFalse(l.advise("o1","s2")["change_strategy"])
            with self.assertRaises(ValueError):
                l.record("e2","o1","s1","c"*64,"progress")
            l.record("e3","o1","s2","c"*64,"progress")
            self.assertFalse(l.advise("o1","s1")["change_strategy"])
            l.close()

if __name__=="__main__":
    unittest.main()
