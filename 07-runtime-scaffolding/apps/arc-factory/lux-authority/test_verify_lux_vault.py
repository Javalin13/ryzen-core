import subprocess
import unittest
import verify_lux_vault as v

def response(code,text,stdout=b""):
    return subprocess.CompletedProcess([],code,stdout,text)

class VaultBoundaryTests(unittest.TestCase):
    def test_official_host_key_pin(self):
        self.assertEqual(v.host_key_fingerprint(v.HOST_KEY),v.HOST_FP)
    def test_wrong_host(self):
        with self.assertRaises(v.Refused):v.host_key_fingerprint(v.HOST_KEY.replace("github.com","example.com"))
    def test_changed_host_key(self):
        self.assertNotEqual(v.host_key_fingerprint(v.HOST_KEY[:-1]+"A"),v.HOST_FP)
    def test_private_repo_denial(self):
        self.assertTrue(v.explicit_read_denial(response(128,b"remote: Repository not found.")))
    def test_disabled_credentials_prompt(self):
        self.assertTrue(v.explicit_read_denial(response(128,b"fatal: could not read Username for 'https://github.com': terminal prompts disabled")))
    def test_read_success_not_denial(self):
        self.assertFalse(v.explicit_read_denial(response(0,b"Repository not found")))
    def test_read_network_error_not_denial(self):
        self.assertFalse(v.explicit_read_denial(response(128,b"Connection timed out")))
    def test_readonly_key_denial(self):
        self.assertTrue(v.explicit_deploy_write_denial(response(128,b"ERROR: The key you are authenticating with has been marked as read only.")))
    def test_write_success_not_denial(self):
        self.assertFalse(v.explicit_deploy_write_denial(response(0,b"the key you are authenticating with has been marked as read only")))
    def test_generic_write_error_not_denial(self):
        self.assertFalse(v.explicit_deploy_write_denial(response(128,b"Permission denied (publickey).")))
    def test_gateway_probe_compiles(self):
        compile(v.PRIME_PROBE,"<test-prime-probe>","exec")
        self.assertIn("'--dry-run','--no-verify'",v.PRIME_PROBE)
    def test_distinct_vault_and_core(self):
        self.assertNotEqual(v.VAULT_HTTPS,v.CORE_URL)
    def test_no_production_switch(self):
        self.assertNotEqual(v.ROOT,v.POLICY.parent)

    def test_explicit_403_both_classifiers(self):
        import ast
        node=next(n for n in ast.parse(v.PRIME_PROBE).body
                  if isinstance(n,ast.FunctionDef) and n.name=="denied")
        ns={}
        exec(compile(ast.Module(body=[node],type_ignores=[]),"<classifier>","exec"),ns)
        cases=[
            (128,b"remote: Write access to repository not granted.\nfatal: The requested URL returned error: 403",True),
            (128,b"The requested URL returned error: 403",False),
            (128,b"Write access to repository not granted.",False),
            (128,b"Could not resolve host: github.com",False),
            (128,b"Connection timed out",False),
            (128,b"The requested URL returned error: 500",False),
            (128,b"Repository not found",True),
            (0,b"Write access to repository not granted. The requested URL returned error: 403",False),
        ]
        for code,raw,expected in cases:
            with self.subTest(code=code,raw=raw):
                r=response(code,raw)
                self.assertEqual(v.explicit_read_denial(r),expected)
                self.assertEqual(ns["denied"](r),expected)

if __name__=="__main__":unittest.main()
