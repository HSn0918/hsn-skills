from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_java_ddd import scan_java


class LayerRulesTest(unittest.TestCase):
    def check_cases(self, package, cases, mapped=False):
        with TemporaryDirectory(prefix="bounded-layers-") as folder:
            expected = {}
            for index, (source, rules) in enumerate(cases):
                path = Path(folder) / f"Example{index}.java"
                path.write_text(f"package shop.{package};\n{source}", encoding="utf-8")
                expected[path] = rules
            policy = {"domain.allowJpaMapping": mapped}
            findings = scan_java(list(expected), policy=policy, disabled=["style"])
            for path, rules in expected.items():
                with self.subTest(source=path.read_text()):
                    self.assertCountEqual([key for _, key, _ in findings[path]], rules)

    def test_mapped_imports(self):
        wildcard = "import jakarta.persistence.*; "
        cases = [
            (wildcard + '@Entity class A { @Id String id; String label = "Query"; }', []),
            (wildcard + "class A {}", ["DDD002"]),
            (wildcard + "import foo.Query; @Entity class A { Query q; }", []),
            ("import jakarta.persistence.ConstraintMode; class A {}", []),
            ('import org.hibernate.annotations.SQLRestriction; @SQLRestriction("active") class A {}', []),
            ('import org.hibernate.annotations.SQLDelete; @SQLDelete(sql="delete") class A {}',
             ["DDD002", "DDD015"]),
        ]
        for member in ("EntityManager db;", "Query q;", "TypedQuery<A> read() { return null; }",
                       "void write() { Persistence.createEntityManagerFactory(null); }",
                       "@PersistenceContext Object db;", "StoredProcedureQuery proc;"):
            cases.append((wildcard + "@Entity class A { " + member + " }", ["DDD002"]))
        self.check_cases("domain", cases, mapped=True)

    def test_default_policy(self):
        self.check_cases("domain", [
            ("import jakarta.persistence.*; @Entity class A {}", ["DDD002"]),
            ("import jakarta.persistence.ConstraintMode; class A {}", ["DDD002"]),
            ('import org.hibernate.annotations.SQLRestriction; @SQLRestriction("active") class A {}',
             ["DDD002", "DDD015"]),
        ])

    def test_external_messages(self):
        self.check_cases("rpc.server", [
            ("import com.google.rpc.ErrorInfo; class A { com.google.rpc.Status.Builder b; }", []),
            ("import com.google.rpc.Status; class A {}", []),
            ("import other.rpc.Status; class A {}", ["DDD006"]),
            ("import other.rpc.api.ErrorInfo; class A {}", ["DDD006"]),
            ("import com.google.rpc.internal.Status; class A {}", ["DDD006"]),
        ])
        self.check_cases("domain", [("import com.google.rpc.Status; class A {}", ["DDD002"])])
