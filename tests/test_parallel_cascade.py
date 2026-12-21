"""A-service verifier scheduling. Tests never require model weights or a GPU."""
import unittest
from importlib.util import find_spec
from threading import Barrier
from unittest.mock import Mock, patch

from PIL import Image


@unittest.skipUnless(find_spec("torch") and find_spec("torchvision"), "Requires PyTorch")
class ParallelCascadeTests(unittest.TestCase):
    def setUp(self):
        import torch
        from backend import cascade
        from backend.parallel_cascade import ParallelCascade

        self.torch = torch
        self.cascade = cascade
        self.image = Image.new("RGB", (100, 100))
        detector = Mock()
        detector.parameters.side_effect = lambda: iter([torch.empty(1)])
        detector.return_value = [dict(
            boxes=torch.tensor([[0., 0., 10., 10.], [5., 5., 10., 10.],
                                [5., 5., 10., 10.], [0., 0., 3., 3.],
                                [1., 1., 20., 20.], [3., 3., 7., 7.]]),
            scores=torch.tensor([0.99, 0.98, 0.97, 0.8, 0.75, 0.74]),
            labels=torch.tensor([1, 1, 1, 1, 2, 1]),
        )]
        self.model = cascade.Cascade.__new__(cascade.Cascade)
        self.model.device = "cuda"
        self.model.pipe = detector, "large", 0.28, "small", -0.25
        self.cuda = self.enterContext(patch.object(torch.cuda, "Stream", side_effect=[Mock(), Mock()]))
        self.enterContext(patch.object(torch.cuda, "current_stream", return_value=Mock()))
        self.enterContext(patch.object(torch.cuda, "stream"))
        self.parallel = ParallelCascade(self.model)
        self.addCleanup(self.parallel.close)

    def test_two_workers_preserve_original_order_and_diagnostics(self):
        def evidence(net, patches, scores):
            return 0.9 - scores if net == "large" else 0.65 - scores

        gate = Barrier(2, timeout=5)

        def concurrent(net, patches, scores):
            self.assertTrue(self.torch.is_inference_mode_enabled())
            gate.wait()
            return evidence(net, patches, scores)

        with patch.object(self.cascade, "evidence", side_effect=evidence):
            expected = self.model.predict(self.image)
        with patch.object(self.cascade, "evidence", side_effect=concurrent):
            for _ in range(2):
                self.assertEqual(self.parallel(self.image), expected)
        self.assertEqual(self.cuda.call_count, 2)
        self.assertEqual([b["verifier"] for b in expected["boxes"]], ["joint-11", "joint-13", None])
        self.assertEqual(len(expected["rejected_boxes"]), 1)
        self.assertEqual(len(expected["duplicate_boxes"]), 1)

    def test_empty_or_single_group_skips_parallel_dispatch(self):
        torch = self.torch
        with patch.object(self.parallel, "_parallel") as dispatch, patch.object(
            self.parallel, "_verify", return_value=torch.tensor([True])
        ) as verify:
            for flags in ([], [True], [False]):
                tiny = torch.tensor(flags, dtype=torch.bool)
                result = self.parallel._review(None, torch.empty((len(flags), 4)),
                                               torch.empty(len(flags)), tiny)
                self.assertEqual(result.tolist(), [True] * len(flags))
            dispatch.assert_not_called()
            self.assertEqual(verify.call_count, 2)

    def test_out_of_memory_retries_serially_without_reloading(self):
        torch = self.torch
        with patch.object(self.parallel, "_on_stream", side_effect=torch.cuda.OutOfMemoryError), \
                patch.object(self.cascade, "evidence", side_effect=lambda n, x, s: -s):
            self.assertEqual(self.parallel(self.image), self.model.predict(self.image))
        self.assertEqual(self.model.pipe[0].call_count, 2)

    def test_worker_error_does_not_leak_into_next_request(self):
        with patch.object(self.parallel, "_verify", side_effect=RuntimeError("worker")):
            with self.assertRaisesRegex(RuntimeError, "worker"):
                self.parallel(self.image)
        with patch.object(self.cascade, "evidence", side_effect=lambda n, x, s: -s):
            self.assertEqual(self.parallel(self.image), self.model.predict(self.image))
