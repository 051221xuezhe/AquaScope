"""Metrics for the five FMPD labels and class-agnostic phytoplankton detection."""
from fmpd import NAMES, NON_TARGET


def classification(matrix, names=NAMES):
    f1 = {}
    total = sum(map(sum, matrix))
    for i, name in enumerate(names):
        # Marine classes have no validation ground truth. Marine predictions on
        # FMPD still count as errors in accuracy and recall.
        if i >= len(NAMES) and not sum(matrix[i]):
            continue
        denominator = sum(matrix[i]) + sum(row[i] for row in matrix)
        f1[name] = 2 * matrix[i][i] / max(1, denominator)
    return {"macro_f1": sum(f1.values()) / len(f1), "f1": f1,
            "accuracy": sum(row[i] for i, row in enumerate(matrix)) / max(total, 1),
            "confusion_true_by_pred": matrix}


def iou(a, b):
    w = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    h = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area_a = (a[2]-a[0]) * (a[3]-a[1])
    area_b = (b[2]-b[0]) * (b[3]-b[1])
    return w*h / (area_a + area_b - w*h)


def detection(records, threshold=0.5):
    """Each record contains a ground truth image and descending-score predictions."""
    ranks, per_image = [], []
    total = tp = fp = distractor_fp = 0
    for im, preds in records:
        truth = [o["box"] for o in im["objects"] if o["category"] != NON_TARGET]
        distractors = [o["box"] for o in im["objects"] if o["category"] == NON_TARGET]
        actual = len(truth)
        total += actual
        count = 0
        for score, box in sorted(preds, key=lambda item: -item[0]):
            overlap, idx = max(((iou(box, gt), j) for j, gt in enumerate(truth)), default=(0, -1))
            match = overlap >= 0.5
            if match:
                truth.pop(idx)
            ranks.append((score, match))
            if score >= threshold:
                count += 1
                tp += int(match)
                fp += int(not match)
                if not match and any(iou(box, b) >= 0.5 for b in distractors):
                    distractor_fp += 1
        per_image.append({"file": im["file_name"], "actual": actual, "predicted": count})
    # All-point interpolation of the precision-recall curve at IoU 0.5.
    ranks.sort(key=lambda item: -item[0])
    hit, precisions = 0, []
    for i, (_, match) in enumerate(ranks, 1):
        hit += int(match)
        precisions.append(hit/i)
    peak = area = 0.0
    for (_, match), precision in zip(reversed(ranks), reversed(precisions)):
        peak = max(peak, precision)
        if match:
            area += peak
    return {"ap50": area/total if total else None, "threshold": threshold,
            "precision": tp/(tp+fp) if tp+fp else 0, "recall": tp/total if total else None,
            "false_positives": fp, "distractor_fp": distractor_fp,
            "count_mae": sum(abs(r["actual"]-r["predicted"]) for r in per_image)/len(per_image),
            "counts": per_image}
