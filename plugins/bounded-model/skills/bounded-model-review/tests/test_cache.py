"""The optimization must not change diagnostics or skip checks after an input change."""

import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import java_runner
from check_java_ddd import scan_java


@unittest.skipUnless(hasattr(os, "getuid"), "private POSIX cache")
class CacheTest(unittest.TestCase):
    def test_incremental(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            a, b = root / "A.java", root / "B.java"
            a.write_text("package a.domain; class A {}", encoding="utf-8")
            b.write_text("package a.domain; record B(int x) {}", encoding="utf-8")

            def scan(**kwargs):
                return scan_java([a, b], cache_dir=root, **kwargs)

            with patch.object(java_runner, "parse", wraps=java_runner.parse) as parse:
                first = scan()
                self.assertEqual(first[b][0][1], "DDD001")
                self.assertEqual(first, scan())
                self.assertEqual(parse.call_count, 1)
                original = b.stat()
                b.write_text("package a.domain; record C(int x) {}", encoding="utf-8")
                os.utime(b, ns=(original.st_atime_ns, original.st_mtime_ns))
                updated = scan()
                self.assertNotEqual(first[b], updated[b])
                self.assertEqual(parse.call_args.args[2], [b])
                self.assertEqual(scan(disabled={"DDD001"})[b], [])
                self.assertEqual(parse.call_args.args[2], [a, b])
                self.assertEqual(scan(result_cache=False), updated)
                self.assertEqual(parse.call_args.args[2], [a, b])
                self.assertEqual(scan(cache=False), updated)
                self.assertEqual(parse.call_count, 5)

    def test_reject_shared_directory(self):
        with TemporaryDirectory() as directory:
            root = java_runner.private_cache(directory)
            root.chmod(0o755)
            self.assertIsNone(java_runner.private_cache(directory))

    def test_parse_failure_does_not_cache_partial_result(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "Wrong.java"
            path.write_text("class Wrong {", encoding="utf-8")
            with self.assertRaises(ValueError):
                scan_java([path], cache_dir=directory)
            self.assertEqual(list(Path(directory).rglob("*.json")), [])
