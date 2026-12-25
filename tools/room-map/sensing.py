"""Room-specific CSI fingerprints. No raw samples or upstream poses leave this process."""
import math
from statistics import fmean, pstdev

SECONDS = 1.25
MIN_PACKETS = 6
TRIAL = 12
SETTLE = 12


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def shape(amplitudes):
    # The server publishes at most 56 amplitudes even on a wider grid.
    if not isinstance(amplitudes, list) or len(amplitudes) < 56:
        return None
    bins = amplitudes[2:56]
    if not all(number(x) and 0 <= x <= 10000 for x in bins) or sum(x > 0 for x in bins) < 36:
        return None
    values = list(map(math.log1p, bins))
    # Exclude null/guard tones from gain estimation without shifting tone indices.
    gain = fmean(x for x in values if x > 0)
    return [x - gain if x else 0.0 for x in values]


def features(rows):
    columns = list(zip(*rows))
    return [fmean(col) for col in columns] + [pstdev(col) for col in columns]


def links(frame, now):
    if (not isinstance(frame, dict) or frame.get("type") != "sensing_update"
            or frame.get("source") != "esp32" or not number(frame.get("timestamp"))
            or not -.1 <= now - frame["timestamp"] <= .5
            or not number(frame.get("age_ms")) or not 0 <= frame["age_ms"] <= 300):
        return {}
    fresh = {}
    for row in frame.get("node_features") or []:
        age = row.get("last_seen_ms")
        if row.get("stale") is False and number(age) and 0 <= age <= 250:
            fresh[row["node_id"]] = age
    result = {}
    for node in frame.get("nodes") or []:
        key, grid = node.get("node_id"), node.get("subcarrier_count")
        if type(key) is not int or not 0 <= key <= 255 or key not in fresh:
            continue
        v = shape(node.get("amplitude"))
        if v and type(grid) is int and grid >= 56 and number(node.get("rssi_dbm")):
            if key in result:
                return {}
            result[key] = (grid, v, round(node["rssi_dbm"]))
    return result


class Windows:
    """Only emit joint windows over the same time span, never mix old and new links."""
    def __init__(self):
        self.signature = ()
        self.last = {}
        self.stamp = None
        self.start = None
        self.stats = []
        self.rows = {}
        self.interrupted = True

    def add(self, frame, now):
        self.interrupted = False
        nodes = links(frame, now)
        signature = tuple(sorted((k, n[0]) for k, n in nodes.items()))
        stamp = frame.get("timestamp") if nodes else None
        if (not nodes or signature != self.signature or self.stamp is None
                or stamp < self.stamp or stamp - self.stamp > .55):
            self.__init__()
            self.signature = signature
            if not nodes:
                return None
            self.start = stamp
            self.rows = {k: [] for k in nodes}
        if stamp == self.stamp:
            return None
        self.stamp = stamp
        for k, (_, v, _) in nodes.items():
            if self.last.get(k) != v:
                self.rows[k].append(v)
                self.last[k] = v
        self.stats = [dict(id=k, dbm=nodes[k][2], samples=len(self.rows[k])) for k, _ in signature]
        if stamp - self.start < SECONDS:
            return None
        self.start = stamp
        rows, self.rows = self.rows, {k: [] for k in nodes}
        if min(map(len, rows.values())) < MIN_PACKETS:
            self.interrupted = True
            return None
        return [x for k, _ in signature for x in features(rows[k])]


def distance(v, center, scale):
    return fmean((x - m)**2 / s for x, m, s in zip(v, center, scale, strict=True))


def fit(trials):
    # Use within-scene variance, so informative differences between scenes survive.
    means = {label: list(map(fmean, zip(*rows))) for label, rows in trials.items()}
    residuals = [[(x - m)**2 for x, m in zip(v, means[label], strict=True)]
                 for label, rows in trials.items() for v in rows]
    scale = [.0025 + fmean(col) for col in zip(*residuals)]
    radii = {}
    for label, rows in trials.items():
        ds = sorted(distance(v, means[label], scale) for v in rows)
        radii[label] = max(.04, 2.5 * ds[-2])
    return means, scale, radii


def predict(model, v):
    centers, scale, radii = model
    (best, label), (second, _), *_ = sorted(
        (distance(v, m, scale), name) for name, m in centers.items())
    if best > radii[label] or best >= .90 * second:
        return None
    return label


class Experiment:
    """Train all scenes first, freeze, then check each against a separate visit."""
    def __init__(self, labels):
        self.labels = labels
        self.signature = ()
        self.trials = {}
        self.checks = {}
        self.model = None
        self.individual = {}
        self.capture = None
        self.message = ""
        self.clear()

    def clear(self):
        self.candidate = self.match = None

    def cancel(self, reason):
        self.clear()
        self.capture = None
        self.message = reason

    def ready(self):
        return len(self.checks) == len(self.labels) and all(c["pass"] for c in self.checks.values())

    def begin(self, label, signature, now):
        if self.capture or label not in self.labels or len(signature) < 2:
            raise ValueError("Choose a scene with at least two live receivers.")
        if self.signature and signature != self.signature:
            raise ValueError("Restore the original receivers or start a new experiment.")
        if not self.model and label in self.trials:
            raise ValueError("Finish all training scenes before checking them.")
        self.signature = signature
        self.clear()
        self.checks.pop(label, None)
        self.message = ""
        self.capture = dict(label=label, start=now + SETTLE, rows=[])

    def update(self, signature, vector, now):
        if signature != self.signature:
            if self.capture:
                self.cancel("Receiver set or grid changed. Retry with the original layout.")
            self.clear()
            return
        if self.capture:
            job = self.capture
            if now > job["start"] + TRIAL * SECONDS + 8:
                self.cancel("Too few usable windows. Check the radio links and repeat.")
            elif vector and now >= job["start"] + SECONDS:
                job["rows"].append(vector)
                if len(job["rows"]) == TRIAL:
                    self.finish(job["label"], job["rows"])
            return
        if self.ready() and vector:
            label = predict(self.model, vector)
            self.match = label if label == self.candidate else None
            self.candidate = label

    def finish(self, label, rows):
        self.capture = None
        if not self.model:
            self.trials[label] = rows
            if len(self.trials) == len(self.labels):
                self.model = fit(self.trials)
                # Diagnose placement by scoring each link on the same checks.
                # These scores never override the all-link decision.
                for i, (key, _) in enumerate(self.signature):
                    part = slice(i * 108, (i + 1) * 108)
                    single = {name: [v[part] for v in samples]
                              for name, samples in self.trials.items()}
                    self.individual[key] = (part, fit(single))
            self.message = "Reference saved. Change position before the next trial."
            return
        results = [predict(self.model, v) for v in rows]
        hits = results.count(label)
        errors = TRIAL - hits - results.count(None)
        passed = hits >= 10 and not errors
        by_link = {key: sum(predict(model, v[part]) == label for v in rows)
                   for key, (part, model) in self.individual.items()}
        self.checks[label] = {"hits": hits, "wrong": errors, "pass": passed, "links": by_link}
        self.message = ("Check passed." if passed else
                        "Check failed. Review placement or reduce the number of scenes and retrain.")
