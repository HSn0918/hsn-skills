import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_dependencies import forbidden_dependency, pom_violations


def pom(module, *targets):
    dependencies = "".join(
        f"<dependency><artifactId>{target}</artifactId></dependency>" for target in targets
    )
    return (
        f"<project><artifactId>{module}</artifactId>"
        f"<dependencies>{dependencies}</dependencies></project>"
    )


class DependencyTests(unittest.TestCase):
    def test_known_and_unknown_directions(self):
        for source, target in (
            ("domain", "infrastructure"), ("application", "rpc"),
            ("interfaces", "domain"), ("infrastructure", "rpc-server"),
            ("rpc-api", "application"), ("rpc-client", "rpc-server"),
            ("rpc-server", "infrastructure"), ("rpc", "interfaces"),
        ):
            with self.subTest(source=source, target=target):
                self.assertTrue(forbidden_dependency(source, target))
        for source, target in (
            ("application", "domain"), ("domain", "domain"), ("domain", None),
            ("bootstrap", "infrastructure"), ("rpc-client", "rpc-api"),
            ("rpc-server", "application"), ("infrastructure", "rpc-client"),
        ):
            with self.subTest(source=source, target=target):
                self.assertFalse(forbidden_dependency(source, target))

    def test_explicit_module_dependencies(self):
        source = pom("my-pay-application", "my-pay-domain", "user-rpc-api", "my-pay-interfaces")
        hits = list(pom_violations(source))
        self.assertEqual([rule for _, rule, _ in hits], ["DDD005", "DDD005"])
        for (offset, _, detail), target in zip(hits, ("user-rpc-api", "my-pay-interfaces")):
            self.assertEqual(offset, source.index(f"<artifactId>{target}"))
            self.assertIn(target, detail)

    def test_rpc_ownership(self):
        source = pom("a-rpc-server", "a-rpc-api", "a-application", "b-rpc-api", "a-rpc-client")
        self.assertEqual([rule for _, rule, _ in pom_violations(source)], ["DDD006", "DDD006"])
        self.assertEqual(list(pom_violations(pom("a-rpc-client", "b-rpc-api"))), [])
        self.assertEqual(list(pom_violations(pom("a-rpc-api", "grpc-api", "protobuf-java"))), [])

    def test_direct_dependencies_only(self):
        source = """<project xmlns="http://maven.apache.org/POM/4.0.0">
          <parent><artifactId>root-infrastructure</artifactId></parent>
          <artifactId>a-domain</artifactId>
          <dependencies>
            <!-- <dependency><artifactId>a-interfaces</artifactId></dependency> -->
            <dependency><artifactId>a-interfaces</artifactId><scope> test </scope></dependency>
            <dependency><artifactId>shared</artifactId><exclusions>
              <exclusion><artifactId>a-infrastructure</artifactId></exclusion>
            </exclusions></dependency>
            <dependency><!-- 中文 --><artifactId>a-application</artifactId>
              <scope>provided</scope></dependency>
          </dependencies>
          <dependencyManagement><dependencies>
            <dependency><artifactId>a-application</artifactId></dependency>
          </dependencies></dependencyManagement>
          <build><plugins><plugin><dependencies>
            <dependency><artifactId>a-interfaces</artifactId></dependency>
          </dependencies></plugin></plugins></build>
        </project>"""
        (offset, rule, _), = pom_violations(source)
        self.assertEqual((offset, rule), (source.index("<artifactId>a-application"), "DDD005"))

    def test_ignore_ambiguous_artifacts(self):
        targets = ("grpc-api", "spring-boot-starter-data-redis", "${prefix}-infrastructure")
        self.assertEqual(list(pom_violations(pom("a-domain", *targets))), [])
        self.assertEqual(list(pom_violations(pom("a-bootstrap", "a-infrastructure"))), [])

    def test_unreadable_pom(self):
        for source in ("<project>", "<configuration/>", "<!DOCTYPE project><project/>"):
            with self.subTest(source=source), self.assertRaises(ValueError):
                list(pom_violations(source))


if __name__ == "__main__":
    unittest.main()
