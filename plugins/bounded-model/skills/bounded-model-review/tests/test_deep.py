"""End-to-end symbol, boundary and call graph checks against one source batch."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CHECK = Path(__file__).resolve().parents[1] / "scripts/check_java_ddd.py"
SOURCES = {
    "domain.AggregateRoot": "public interface AggregateRoot {}",
    "domain.Entity": "public interface Entity {}",
    "domain.Line": """public class Line implements Entity {
        public int amount;
        public void change() { amount++; }
        public void observe() { int amount = 0; amount++; }
    }""",
    "domain.Customer": "public class Customer implements AggregateRoot {}",
    "domain.Order": """public class Order implements AggregateRoot {
        private Line line;
        private Customer customer;
        private String customerId;
        public int state;
        public void approve() { this.state = 1; }
        public void approve(int state) { state++; }
        public Line leak() { return this.line; }
        public Line safe(Line line) { return line; }
        public Line copy() { return new Line(); }
        public void contact(shop.rpc.client.Bank bank) { bank.pay(); }
        public void local(LocalClient bank) { bank.pay(); }
        public void confirm() { update(); }
        private void update() { state++; }
    }
    class LocalClient { void pay() {} }""",
    "domain.OrderRepository": """public interface OrderRepository {
        void save(Order order);
        Order find();
    }""",
    "domain.LineRepository": "public interface LineRepository { void save(Line line); }",
    "rpc.client.Bank": "public interface Bank { void pay(); }",
    "interfaces.WebController": """import shop.domain.*;
    class WebController {
        void bad(Order order) { order.approve(); }
        void good(Order order) { order.approve(1); }
        void field(Order order) { order.state++; }
        void viaHelper(Order order) { order.confirm(); }
    }""",
    "application.Change": """import shop.domain.*;
    class Change {
        void bad(Line line) { line.change(); }
        void good(Line line, Order order) { line.observe(); order.approve(); }
        int price(int total, int n) { if (n > 2) return total * n / 4 + 1; return total; }
        int offset(int page, int size) { return page * size; }
        void field(Line line) { line.amount = 2; }
    }""",
    "interfaces.Consumer": """import shop.domain.*;
    @interface KafkaListener {}
    class Consumer {
        @KafkaListener void bad(Order order) { order.approve(); }
        @KafkaListener void good(Inbox inbox, String id, Handler handler) {
            if (!inbox.claim(id)) return;
            handler.handle(id);
        }
        void helper(Order order) { order.approve(); }
    }
    interface Inbox { boolean claim(String id); }
    interface Handler { void handle(String id); }""",
    "application.Transaction": """import shop.rpc.client.Bank;
    enum Propagation { REQUIRED, NOT_SUPPORTED }
    @interface Transactional { Propagation propagation() default Propagation.REQUIRED; }
    class Transaction {
        @Transactional public void bad(Payment payment) { payment.charge(); }
        @Transactional public void direct(Bank bank) { bank.pay(); }
        @Transactional public void delayed(Bank bank) { Runnable callback = () -> bank.pay(); }
        @Transactional public void safe(PaymentImpl payment) { payment.suspend(); }
        void badSelf(Bank bank) { this.direct(bank); }
        void goodSelf(Transaction proxy, Bank bank) { proxy.direct(bank); }
        @Transactional public void async(PaymentImpl payment) { payment.later(); }
        @Transactional public void recursive(Bank bank) { recurse(bank); }
        void recurse(Bank bank) { if (bank == null) recurse(bank); else bank.pay(); }
        @Transactional public void local() { java.net.http.HttpClient.newHttpClient().version(); }
        @java.lang.annotation.Target(java.lang.annotation.ElementType.TYPE_USE)
        @interface Tag { String value(); }
        void typed(@Tag("NEVER_EMIT") int[] arg) { typed(arg); }
    }""",
    "application.Payment": "interface Payment { void charge(); }",
    "application.PaymentImpl": """class PaymentImpl implements Payment {
        shop.rpc.client.Bank bank;
        public void charge() { delegate(); }
        void delegate() { bank.pay(); }
        @Transactional(propagation=Propagation.NOT_SUPPORTED) public void suspend() { bank.pay(); }
        @Async public void later() { bank.pay(); }
    }
    @interface Async {}""",
    "application.OrderQueryService": """import shop.domain.*;
    class OrderQueryService {
        OrderRepository orders;
        void bad(Order order) { write(order); }
        private void write(Order order) { orders.save(order); }
        Order good() { return orders.find(); }
    }""",
    "application.PricingService": """interface PricingService { int price(); }
    class PricingServiceImpl implements PricingService { public int price() { return 0; } }
    interface TaxService { int tax(); }
    class TaxServiceImpl implements TaxService { public int tax() { return 0; } }
    class Checkout { TaxService taxes; }
    """,
    "rpc.server.Endpoint": """import shop.domain.*;
    class Endpoint {
        void load(OrderRepository repo) { repo.find(); }
        void change(Order order) { order.approve(); }
        void read(Order order) { order.approve(1); }
    }""",
}


class DeepRulesTest(unittest.TestCase):
    def check(self, *options, policy=None):
        with tempfile.TemporaryDirectory() as temp:
            if policy:
                Path(temp, ".bounded-model.yaml").write_text("version: 1\n" + policy, encoding="utf-8")
            for name, body in SOURCES.items():
                package, _, simple = name.rpartition(".")
                file = Path(temp, "src/main/java/shop", *package.split("."), simple + ".java")
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(f"package shop.{package};\n{body}\n", encoding="utf-8")
            result = subprocess.run([sys.executable, str(CHECK), "check", "--deep", "--full",
                                     "--format", "json", *options], cwd=temp,
                                    capture_output=True, text=True, timeout=90)
            self.assertIn(result.returncode, (0, 1), result.stderr)
            report = json.loads(result.stdout)
            self.assertFalse(report["partial"])
            self.assertNotIn("NEVER_EMIT", result.stdout)
            self.calls = report["calls"]
            return report["findings"]

    def test_full(self):
        findings = self.check()
        expected = {
            16: [("WebController.java", n) for n in (4, 6, 7)],
            17: [("Change.java", n) for n in (4, 8)],
            18: [("Order.java", 12)], 19: [("Consumer.java", 5)],
            20: [("Transaction.java", n) for n in (6, 7, 13)],
            21: [("Transaction.java", 10)], 22: [("Order.java", 9)],
            23: [("LineRepository.java", 2)], 24: [("PricingService.java", 2)],
            25: [("OrderQueryService.java", 5)], 26: [("Order.java", 4)],
            27: [("Change.java", 6)], 28: [("Consumer.java", 5)],
        }
        for number, locations in expected.items():
            with self.subTest(rule=number):
                actual = [(Path(f["path"]).name, f["line"]) for f in findings
                          if f["rule"] == f"DDD{number:03}"]
                self.assertCountEqual(locations, actual)
        rpc = [f["line"] for f in findings if f["rule"] == "DDD006" and f["line"] > 2]
        self.assertCountEqual([4, 5], rpc)
        path = next(f["detail"] for f in findings if f["rule"] == "DDD020" and f["line"] == 6)
        self.assertRegex(path, r"Transaction.bad.*PaymentImpl.charge.*PaymentImpl.delegate.*Bank.pay")

        edges = {(c["from"], c["to"], c["line"]) for c in self.calls}
        self.assertIn(("shop.application.Transaction.bad(shop.application.Payment)",
                       "shop.application.PaymentImpl.charge()", 6), edges)
        self.assertIn(("shop.application.PaymentImpl.delegate()", "shop.rpc.client.Bank.pay()", 5), edges)
        self.assertFalse(any(".delayed(" in caller for caller, _, _ in edges))
        self.assertTrue(any(caller.endswith(".typed(int[])") for caller, _, _ in edges))

    def test_rpc_options(self):
        for allowed, retained in [("RepositoryAccess", 5), ("AggregateMutation", 4)]:
            with self.subTest(allowed=allowed):
                findings = self.check(policy=f"rpc:\n  allow{allowed}: true\n")
                self.assertEqual([retained], [f["line"] for f in findings
                                              if f["rule"] == "DDD006" and f["line"] > 2])

    def test_graph_disabled(self):
        findings = self.check("--disable-component", "call-graph", "--disable-rule", "DDD016")
        self.assertEqual([], self.calls)
        self.assertEqual([7], [f["line"] for f in findings if f["rule"] == "DDD020"])
        self.assertFalse(any(f["rule"] in {"DDD016", "DDD025"} for f in findings))


if __name__ == "__main__":
    unittest.main()
