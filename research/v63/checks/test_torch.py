import importlib.util
import unittest


@unittest.skipUnless(
    all(importlib.util.find_spec(k) for k in ("torch", "sklearn", "pandas", "numpy")),
    "Optional training dependencies",
)
class TorchEndToEnd(unittest.TestCase):
    def test_full_and_short_tools_are_interchangeable(self):
        from campuspause.agent import Assistant, workspace

        for key, mode in [("low", "full"), ("steady", "light"), ("partial", "full")]:
            outputs = []
            for backend in ["python", "torch"]:
                c = workspace(key)
                c["settings"]["mode"] = mode
                bot = Assistant(backend=backend)
                result = bot.send(c, "下午五点到六点想散步")
                self.assertEqual(result["energy"]["backend"], backend)
                outputs.append(result)
            a, b = outputs
            self.assertAlmostEqual(a["energy"]["probability"], b["energy"]["probability"], places=6)
            self.assertEqual(a["plan"]["first"]["kind"], b["plan"]["first"]["kind"])
            self.assertEqual(a["energy"]["observations"], b["energy"]["observations"])
            self.assertEqual(a["energy"]["fallback"], b["energy"]["fallback"])
