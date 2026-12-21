"""Schedule the team's two verifiers on independent CUDA streams."""
from concurrent.futures import ThreadPoolExecutor, wait

import torch

from . import cascade


class ParallelCascade:
    """Reuse the loaded models and streams across single-image requests."""

    def __init__(self, model):
        self.model = model
        self.streams = (torch.cuda.Stream(device=model.device),
                        torch.cuda.Stream(device=model.device))
        # The team's evidence() copies back to CPU, blocking the calling thread.
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="verifier")

    def close(self):
        self.pool.shutdown(wait=True)

    @staticmethod
    @torch.inference_mode()
    def _verify(image, boxes, scores, net, threshold):
        patches = cascade.crop(image, boxes)
        return cascade.evidence(net, patches, scores) < threshold

    @torch.inference_mode()
    def _on_stream(self, stream, *args):
        with torch.cuda.stream(stream):
            return self._verify(*args)

    def _parallel(self, image, jobs):
        parent = torch.cuda.current_stream(image.device)
        pending = []
        try:
            for stream, args in zip(self.streams, jobs, strict=True):
                stream.wait_stream(parent)
                pending.append(self.pool.submit(self._on_stream, stream, *args))
            return [future.result() for future in pending]
        finally:
            # Join both branches even on failure, before releasing the upload lock.
            wait(pending)
            for stream in self.streams:
                parent.wait_stream(stream)

    def _review(self, image, boxes, scores, tiny):
        _, large, large_cut, small, small_cut = self.model.pipe
        groups = [(mask, net, cut) for mask, net, cut in
                  ((tiny, small, small_cut), (~tiny, large, large_cut)) if mask.any()]
        jobs = [(image, boxes[mask], scores[mask], net, cut) for mask, net, cut in groups]
        results = None
        if len(jobs) == 2:
            try:
                results = self._parallel(image, jobs)
            except torch.cuda.OutOfMemoryError:
                # Retry the two groups sequentially with the same resident models.
                pass
        if results is None:
            results = [self._verify(*args) for args in jobs]
        accepted = torch.zeros_like(tiny)
        for (mask, _, _), flags in zip(groups, results, strict=True):
            accepted[mask] = flags
        return accepted

    @torch.inference_mode()
    def __call__(self, image):
        detector = self.model.pipe[0]
        rgb = cascade.pil_to_tensor(image.convert("RGB")).to(next(detector.parameters()).device)
        raw = detector([rgb.float() / 255])[0]
        above = raw["scores"] >= cascade.CUT
        target = (raw["labels"] == 1) & above
        debris = (raw["labels"] == 2) & above
        boxes = raw["boxes"][target].cpu()
        scores = raw["scores"][target].cpu()
        tiny = cascade.small(rgb, boxes)
        accepted = self._review(rgb, boxes, scores, tiny)
        keep = cascade.route(boxes, tiny, accepted)

        # Restore P2 order regardless of which worker completed first.
        output = []
        for label, coords, values in (
            ("target", boxes[keep], scores[keep]),
            ("non-target", raw["boxes"][debris], raw["scores"][debris]),
        ):
            for xyxy, score in zip(coords.tolist(), values.tolist(), strict=True):
                output.append(dict(id=len(output) + 1, label=label, xyxy=xyxy, score=score,
                                   verifier=None, class_name=None, class_score=None))
        small_flags = tiny[keep].tolist()
        for item, is_small in zip(output, small_flags):
            item["verifier"] = "joint-13" if is_small else "joint-11"
        return dict(width=image.width, height=image.height, threshold=cascade.CUT,
                    boxes=output, target_count=len(small_flags),
                    non_target_count=len(output) - len(small_flags),
                    rejected_boxes=boxes[~accepted].tolist(),
                    duplicate_boxes=boxes[accepted & ~keep].tolist())
