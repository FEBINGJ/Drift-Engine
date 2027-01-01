"""Run several organisations on one computer, with Flower's real FedAvg strategy (Phase 5).

Flower normally talks to organisations over a network (SuperLink and SuperNodes) or through its Ray-based simulator. Here
the network is replaced by `LocalGrid`, a few lines of Python that hand each Flower `Message` to the right organisation and
return its reply. Everything else is Flower's: the strategy (`FedAvg`), the message and record types, the weighting, the
aggregation. What it cannot show is network behaviour (delays, dropped connections).

LocalGrid also acts as a guard and a witness:
  * every message is checked: only float32 weight arrays of the model's exact shapes (with no extra bytes in their encoding),
    plus a short list of finite numbers of plausible size, may travel; anything else (a table, an extra array, an unknown
    metric or config entry, a huge `num-examples`) raises `PrivacyViolation`. This is a sanity check of the code path, not a
    proof that weights cannot leak information
  * every message is written to a communication log (round, organisation, direction, bytes)
"""
from __future__ import annotations

import copy
import itertools
import logging
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence

import numpy as np
import pandas as pd
from flwr.app import Array, ArrayRecord, ConfigRecord, Message, MessageType, Metadata, RecordDict
from flwr.serverapp import Grid

from engine.federated.client import OrgClient
from engine.federated.strategy import make_strategy
from engine.models.autoencoder import AEConfig, Autoencoder

TESTED_FLWR = "1.32.1"
ALLOWED_DOWN = {"arrays", "config"}
ALLOWED_UP = {"arrays", "metrics"}
ALLOWED_METRICS = {"num-examples", "train_loss", "eval_loss"}


class PrivacyViolation(RuntimeError):
    """Something other than weights and a few numbers tried to leave an organisation."""


ALLOWED_CONFIG = {"server-round", "local-epochs"}
MAX_EXAMPLES = 10 ** 8


def _check(msg: Message, allowed: set, shapes: Optional[List[tuple]], who: str) -> int:
    """Validate one message's records; return the number of array bytes it carries.

    This is a sanity check on the code path, not a security proof: it makes sure what the organisation's code returns is
    exactly a list of float32 weight arrays of the model's shapes (no extra bytes hidden in the encoding) and a few
    finite numbers of plausible size.
    """
    nbytes = 0
    for key in msg.content.keys():
        if key not in allowed:
            raise PrivacyViolation(f"{who}: record '{key}' is not allowed (allowed: {sorted(allowed)})")
    if "config" in msg.content:
        bad = set(msg.content["config"].keys()) - ALLOWED_CONFIG
        if bad:
            raise PrivacyViolation(f"{who}: config entries {sorted(bad)} are not allowed (allowed: {sorted(ALLOWED_CONFIG)})")
    if "arrays" in msg.content:
        rec = msg.content["arrays"]
        got, total = [], 0
        for k, arr in rec.items():
            nd = arr.numpy()
            if nd.dtype != np.float32:
                raise PrivacyViolation(f"{who}: array {k} has type {nd.dtype}; only float32 weights may travel")
            if len(arr.data) != len(Array(nd).data):  # extra bytes hidden after the array in the encoding
                raise PrivacyViolation(f"{who}: array {k} carries {len(arr.data) - len(Array(nd).data)} unexplained extra bytes")
            got.append(tuple(nd.shape))
            total += int(nd.nbytes)
        if shapes is not None and got != shapes:
            raise PrivacyViolation(f"{who}: arrays {got} are not the model's weights {shapes}")
        nbytes = total
    if "metrics" in msg.content:
        for k, v in msg.content["metrics"].items():
            if k not in ALLOWED_METRICS or not isinstance(v, (int, float)) or isinstance(v, bool) or not np.isfinite(v):
                raise PrivacyViolation(f"{who}: metric '{k}'={v!r} is not an allowed finite number")
            if k == "num-examples" and not (1 <= v <= MAX_EXAMPLES and float(v).is_integer()):
                raise PrivacyViolation(f"{who}: num-examples={v!r} is outside 1..{MAX_EXAMPLES}")
            if k != "num-examples" and v < 0:
                raise PrivacyViolation(f"{who}: metric '{k}' must not be negative")
    return nbytes


class LocalGrid(Grid):
    """In-process stand-in for Flower's Grid. `handlers` maps a node id to a function: message in, reply out."""

    def __init__(self, handlers: Dict[int, Callable[[Message], Message]], names: Optional[Dict[int, str]] = None,
                 weight_shapes: Optional[Sequence[tuple]] = None):
        self.handlers = dict(handlers)
        self.names = names or {n: f"node-{n}" for n in handlers}
        self.shapes = None if weight_shapes is None else [tuple(s) for s in weight_shapes]
        self._run = None
        self._ids = itertools.count(1)
        self.log: List[dict] = []

    # --- the Grid interface Flower's strategies use
    def set_run(self, run) -> None:
        self._run = run

    @property
    def run(self):
        return self._run

    def create_message(self, content, message_type, dst_node_id, group_id, ttl=None) -> Message:
        return Message(content=content, dst_node_id=dst_node_id, message_type=message_type, group_id=group_id, ttl=ttl)

    def get_node_ids(self) -> Iterable[int]:
        return list(self.handlers)

    def push_messages(self, messages):  # pragma: no cover - the strategies use send_and_receive
        raise NotImplementedError("LocalGrid supports send_and_receive only")

    def pull_messages(self, message_ids):  # pragma: no cover
        raise NotImplementedError("LocalGrid supports send_and_receive only")

    def send_and_receive(self, messages: Iterable[Message], *, timeout: Optional[float] = None) -> Iterable[Message]:
        replies = []
        for m in messages:
            md = m.metadata
            content = RecordDict({k: copy.deepcopy(v) for k, v in m.content.items()})  # each organisation gets its own copy
            sent = Message(content=content, metadata=Metadata(
                run_id=0, message_id=f"m{next(self._ids)}", src_node_id=0, dst_node_id=md.dst_node_id,
                reply_to_message_id="", group_id=md.group_id, created_at=time.time(), ttl=md.ttl, message_type=md.message_type))
            who = self.names.get(md.dst_node_id, str(md.dst_node_id))
            cfg = sent.content["config"] if "config" in sent.content else {}
            rnd = int(cfg["server-round"]) if "server-round" in cfg else -1  # Flower puts the round number in the config
            down = _check(sent, ALLOWED_DOWN, self.shapes, f"server -> {who}")
            self._note(rnd, who, "down", md.message_type, down, sent)
            reply = self.handlers[md.dst_node_id](sent)
            up = _check(reply, ALLOWED_UP, self.shapes, f"{who} -> server")
            self._note(rnd, who, "up", md.message_type, up, reply)
            replies.append(reply)
        return replies

    def _note(self, rnd, who, direction, mtype, nbytes, msg):
        self.log.append({"round": rnd, "organisation": who,
                         "direction": direction, "type": mtype, "bytes": nbytes, "records": ",".join(sorted(msg.content.keys()))})

    def comm_frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.log, columns=["round", "organisation", "direction", "type", "bytes", "records"])


@dataclass
class FederatedResult:
    best_round: int
    best_arrays: List[np.ndarray]
    final_arrays: List[np.ndarray]
    history: pd.DataFrame          # round, train_loss, eval_loss (averages over organisations, weighted by days)
    comm: pd.DataFrame
    n_params: int = 0
    orgs: List[str] = field(default_factory=list)


def run_federated(data: Dict[str, tuple], cfg: Optional[AEConfig] = None, rounds: int = 30, local_epochs: int = 2,
                  quiet: bool = True) -> FederatedResult:
    """Federated training of the autoencoder.

    data  {organisation: (X_train, X_val)}; X_val may be None. Each organisation's arrays stay inside its OrgClient.
    Returns the global model of the best round (lowest weighted validation error across organisations) and the history.
    """
    import flwr
    if flwr.__version__ != TESTED_FLWR:
        print(f"NOTE: Flower {flwr.__version__} installed; this code was tested with {TESTED_FLWR} "
              f"(python -m pip install flwr=={TESTED_FLWR}).")
    if len(data) < 2:
        raise ValueError("federated learning needs at least two organisations")
    for o, (_, xv) in data.items():
        if xv is None or len(xv) == 0:
            raise ValueError(f"organisation {o} has no validation days; they are needed to choose the best round "
                             f"(training error would just pick the last one)")
    cfg = cfg or AEConfig()
    orgs = sorted(data)
    n_in = {x[0].shape[1] for x in data.values()}
    if len(n_in) != 1:
        raise ValueError("all organisations must use the same input columns")
    n_inputs = n_in.pop()
    clients = {i + 1: OrgClient(o, data[o][0], data[o][1], cfg, local_epochs) for i, o in enumerate(orgs)}
    init = Autoencoder(n_inputs, cfg).get_parameters()  # one starting point for everybody
    grid = LocalGrid(clients, {i + 1: o for i, o in enumerate(orgs)}, [a.shape for a in init])
    strategy = make_strategy(len(orgs))
    flog = logging.getLogger("flwr")
    old_level = flog.level
    if quiet:
        flog.setLevel(logging.WARNING)
    try:
        result = strategy.start(grid, ArrayRecord(init), num_rounds=rounds,
                                train_config=ConfigRecord({"local-epochs": int(local_epochs)}))
    finally:
        flog.setLevel(old_level)
    tr, ev = result.train_metrics_clientapp, result.evaluate_metrics_clientapp
    hist = pd.DataFrame({"round": sorted(strategy.round_arrays),
                         "train_loss": [float(tr[r]["train_loss"]) for r in sorted(strategy.round_arrays)],
                         "eval_loss": [float(ev[r]["eval_loss"]) for r in sorted(strategy.round_arrays)]})
    best = int(hist.loc[hist["eval_loss"].idxmin(), "round"])
    return FederatedResult(best_round=best, best_arrays=strategy.round_arrays[best].to_numpy_ndarrays(),
                           final_arrays=result.arrays.to_numpy_ndarrays(), history=hist, comm=grid.comm_frame(),
                           n_params=int(sum(a.size for a in init)), orgs=orgs)
