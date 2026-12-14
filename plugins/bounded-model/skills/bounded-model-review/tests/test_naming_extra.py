from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from check_java_ddd import scan_java


class ModelNamingTest(unittest.TestCase):
    def test_model_declarations(self):
        with TemporaryDirectory(prefix="bounded-model-naming-") as directory:
            path = Path(directory) / "Handler.java"
            path.write_text("""package example.application;
import org.springframework.http.ResponseEntity;
class Handler {
    void handle(OrderAggregate order, PriceValueObject priceValueObject) {
        ShippingAddressValueObject address = addresses.get(0);
        OrderAggregate orderAggregate = order;
        ResponseEntity<String> response = send(order);
        var result = new OrderAggregate();
        java.util.List<OrderAggregate> orders = load();
    }
    void save(OrderAggregate o) {}
}
""", encoding="utf-8")
            for mode, expected in (("full-type-name", [4, 5, 11]), ("descriptive", [11])):
                with self.subTest(mode=mode):
                    rows = scan_java([path], policy={"naming.businessVariable": mode})[path]
                    self.assertCountEqual([line for line, rule, _ in rows if rule == "DDD013"], expected)


if __name__ == "__main__":
    unittest.main()
