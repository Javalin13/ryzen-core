import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import credential_scope_inventory as c

class InventoryTests(unittest.TestCase):
    def test_helpers(self):
        for value,expected in [("store","STORE_DEFAULT"),("store --file=/not/printed","STORE_CUSTOM"),
                 ("!gh auth git-credential","GH"),("cache --timeout=300","CACHE"),
                 ("!custom secret","CUSTOM"),("","RESET")]:
            self.assertEqual(c.classify_helper(value),expected)
    def test_no_secret_values(self):
        with tempfile.TemporaryDirectory() as d:
            secret="github_pat_EXAMPLE_NOT_REAL"
            Path(d,".git-credentials").write_text("https://example:"+secret+"@github.com\n")
            output=b"credential.helper\nstore\0http.https://github.com.extraheader\nAuthorization: secret\0"
            with patch.object(c.subprocess,"run",return_value=subprocess.CompletedProcess([],0,output,b"")):
                data=c.inspect({"HOME":d,"GH_TOKEN":secret})
            self.assertEqual(data["github_store_entries"],1)
            self.assertEqual(data["fine_grained_prefix_entries"],1)
            self.assertEqual(data["extraheader_count"],1)
            self.assertNotIn(secret,str(data))
            self.assertNotIn("Authorization",str(data))

if __name__=="__main__":unittest.main()
