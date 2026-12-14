"""Run positive and negative Java declarations through a single compiler batch."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_java_ddd import scan_java


SETTER = """
class Wallet {
    public void setTotal(int value) { total = value; }
    private void setId(int value) {}
    public void settle(int value) {}
    public void setLimits(int minimum, int maximum) {}
    public static void setDefault(String currency) {}
}
"""
LOMBOK = """
import lombok.Setter;
@Setter class Account {
    @Setter(AccessLevel.PRIVATE) int value;
    @Setter(AccessLevel.NONE) int amount;
}
"""
FIELD_DOC = """
class Wallet {
    /**
     * 账户编号。
     */
    @Id private Long id;
    /** 币种。 */
    private String currency;
    private static final int SCALE = 2;
    private long amount = 0;
    int amount() { int total = amount; return total; }
}
"""
QUERY = """
import org.springframework.data.jpa.repository.Query;
interface PayJpaRepository {
    /** 查询全部。 */
    @Query(value = "select p from Pay p") List<Pay> all();
}
"""
PROGRAMMATIC = """
class PaymentAdapter {
    Object find() { return em.createNativeQuery("select * from payments"); }
}
"""

# The package declaration occupies line 1. Assert locations as well as rule names.
CASES = {
    "setter": ("domain", SETTER, [(3, "DDD007")]),
    "other_layer": ("interfaces", SETTER, []),
    "lombok": ("domain", LOMBOK, [(3, "DDD007")]),
    "other_setter": ("domain", LOMBOK.replace("lombok.Setter", "custom.Setter"), []),
    "collections": ("domain", """
        class Cart {
            private final java.util.List<Item> items = new ArrayList<>(List.of(first));
            private final Map<String, Long> costs = Map.of();
            public List<Item> items() { return (this.items); }
            public Map<String, Long> costs() { return costs; }
            public List<Item> snapshot() { return List.copyOf(items); }
            public Collection<Item> filtered(List<Item> items) { return items; }
            public List<Item> local() { List<Item> items = new ArrayList<>(); return items; }
            public List<Item> foreign() { return other.items; }
        }
        class Other { public int items() { return items; } }
    """, [(5, "DDD008")]),
    "backed_views": ("domain", """
        class Counts {
            private final Map<String, Integer> counts = new HashMap<>();
            public Set<String> keys() { return counts.keySet(); }
            public Iterator<Integer> iterator() { return this.counts.values().iterator(); }
            public Set<String> safe() { return Set.copyOf(counts.keySet()); }
            public Set<String> copy() { return new HashMap<>(counts).keySet(); }
            public Set<String> protectedView() { return Collections.unmodifiableSet(counts.keySet()); }
        }
    """, [(4, "DDD008"), (5, "DDD008")]),
    "service": ("application", """
        class PayApplicationService {
            public PayApplicationService(Clock clock) {}
            public void confirm(ConfirmCommand confirmCommand, String id) {}
            public void cancel(String id) {}
            private void log(String id) {}
            public boolean equals(Object obj) {return false;}
            public void clear() {}
            public void submit(@Valid final SubmitCommand submitCommand) {}
        }
        interface PayQueryService { /** 查询总数。 */ int size(CountQuery countQuery); }
        class Helper { public void cancel(String id) {} }
    """, [(4, "DDD011"), (5, "DDD011")]),
    "fields": ("domain.entity.wallet", FIELD_DOC, [(8, "DDD012"), (10, "DDD012")]),
    "non_model_fields": ("domain.service", FIELD_DOC, []),
    "interface": ("domain", """
        interface PayRepository {
            /** Find by id. */
            Pay find(String id);
            /** 关闭。 */
            default void close() { free(); }
            void persist(Pay pay);
        }
    """, [(4, "DDD012"), (7, "DDD012")]),
    "business_variable": ("interfaces", """
        class Handler {
            void handle(OAuth2TokenView oAuth2TokenView, ReservationConfirmCommand cmd) {
                List<Item> items = List.of();
                for (PaymentView v : views) {}
                views.forEach(v -> consume(v));
            }
        }
    """, [(3, "DDD013"), (5, "DDD013")]),
    "jpa_query": ("infrastructure.persistence.jpa", QUERY, []),
    "misplaced_query": ("infrastructure", QUERY, [(5, "DDD014")]),
    "unrelated_query": ("infrastructure", QUERY.replace("org.springframework.data.jpa.repository", "other"), []),
    "programmatic": ("infrastructure", PROGRAMMATIC, [(3, "DDD014")]),
    "persistence": ("infrastructure", PROGRAMMATIC.replace("PaymentAdapter", "JpaPersistence"), []),
    "literals": ("domain", '''
        class Wallet {
            // public void setId(int value) {}
            String sample = "ConfirmCommand cmd;";
            String text = """
                class Holder { public void setName(String name) {} }
                """;
            /* interface Port { void open(); } */
        }
    ''', []),
}


class StyleTest(unittest.TestCase):
    def test_style_rules(self):
        with TemporaryDirectory(prefix="bounded-model-hints-") as directory:
            expected = {}
            for name, (package, body, issues) in CASES.items():
                path = Path(directory) / f"{name}.java"
                path.write_text(f"package example.{package};\n{dedent(body).strip()}\n", encoding="utf-8")
                expected[path] = issues
            findings = scan_java(list(expected))
            for path, issues in expected.items():
                with self.subTest(case=path.stem):
                    actual = [(line, rule) for line, rule, _ in findings[path]]
                    self.assertCountEqual(actual, issues)


if __name__ == "__main__":
    unittest.main()
