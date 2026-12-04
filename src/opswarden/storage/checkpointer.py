"""LangGraph checkpointer backed by DocStore (SQLite locally, Firestore on Cloud Run).

LangGraph's MemorySaver keeps checkpoints in process memory, which the
assignment explicitly rules out as a system of record on Cloud Run. This saver
persists every checkpoint and pending write, so an incident paused at the
human-approval `interrupt()` can be resumed by a *different* process after a
container restart or a redeploy.

Layout (collection paths):
    threads                                   -> one marker doc per thread
    threads/{tkey}/checkpoints                -> one doc per checkpoint (id = checkpoint_id)
    threads/{tkey}/checkpoints/{cid}/writes   -> pending writes for that checkpoint

The structure mirrors langgraph.checkpoint.sqlite.SqliteSaver (same
semantics for get_tuple/list/put/put_writes) re-expressed on a document store.
"""
# Adapted from https://github.com/langchain-ai/langgraph/blob/main/libs/checkpoint-sqlite/langgraph/checkpoint/sqlite/__init__.py
# — SqliteSaver's checkpoint/pending-write semantics and its get_next_version() scheme, re-implemented on DocStore
#   so the same durable checkpointer runs on SQLite locally and on Firestore on Cloud Run.
from __future__ import annotations

import base64
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
)

from opswarden.storage.docstore import DocStore


def _tkey(thread_id: str, ns: str) -> str:
    ns_enc = base64.urlsafe_b64encode(ns.encode()).decode().rstrip("=") if ns else "root"
    return f"{thread_id}~{ns_enc}"


class DocStoreSaver(BaseCheckpointSaver[str]):
    def __init__(self, store: DocStore):
        super().__init__()
        self.store = store

    # ------------------------------------------------------------------ paths
    def _ckpt_col(self, thread_id: str, ns: str) -> str:
        return f"threads/{_tkey(thread_id, ns)}/checkpoints"

    def _writes_col(self, thread_id: str, ns: str, cid: str) -> str:
        return f"threads/{_tkey(thread_id, ns)}/checkpoints/{cid}/writes"

    # ------------------------------------------------------------------ reads
    def _load_writes(self, thread_id: str, ns: str, cid: str) -> list[tuple[str, str, Any]]:
        rows = [d for _, d in self.store.list(self._writes_col(thread_id, ns, cid))]
        rows.sort(key=lambda d: (d.get("task_path", ""), d["task_id"], d["idx"]))
        return [(d["task_id"], d["channel"], self.serde.loads_typed((d["type"], d["value"]))) for d in rows]

    def _to_tuple(self, thread_id: str, ns: str, cid: str, doc: dict[str, Any]) -> CheckpointTuple:
        parent = doc.get("parent_checkpoint_id")
        return CheckpointTuple(
            config={"configurable": {"thread_id": thread_id, "checkpoint_ns": ns, "checkpoint_id": cid}},
            checkpoint=self.serde.loads_typed((doc["type"], doc["checkpoint"])),
            metadata=doc.get("metadata") or {},
            parent_config=(
                {"configurable": {"thread_id": thread_id, "checkpoint_ns": ns, "checkpoint_id": parent}}
                if parent else None
            ),
            pending_writes=self._load_writes(thread_id, ns, cid),
        )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        conf = config["configurable"]
        thread_id = str(conf["thread_id"])
        ns = conf.get("checkpoint_ns", "")
        col = self._ckpt_col(thread_id, ns)
        if cid := get_checkpoint_id(config):
            doc = self.store.get(col, cid)
            return self._to_tuple(thread_id, ns, cid, doc) if doc else None
        # The thread marker tracks the latest checkpoint id per namespace, so the
        # hot path is a point read (no descending query / index needed).
        marker = self.store.get("threads", thread_id) or {}
        cid = (marker.get("latest") or {}).get(ns or "root")
        doc = self.store.get(col, cid) if cid else None
        return self._to_tuple(thread_id, ns, cid, doc) if doc else None

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        if config is not None:
            threads = [(str(config["configurable"]["thread_id"]), config["configurable"].get("checkpoint_ns"))]
        else:
            threads = [(d["thread_id"], None) for _, d in self.store.list("threads")]
        before_id = get_checkpoint_id(before) if before else None
        emitted = 0
        for thread_id, ns_filter in threads:
            namespaces = [ns_filter] if ns_filter is not None else (
                (self.store.get("threads", thread_id) or {}).get("namespaces", [""]))
            for ns in namespaces:
                for cid, doc in self.store.list(self._ckpt_col(thread_id, ns), descending=True,
                                                start_before=before_id):
                    md = doc.get("metadata") or {}
                    if filter and any(md.get(k) != v for k, v in filter.items()):
                        continue
                    yield self._to_tuple(thread_id, ns, cid, doc)
                    emitted += 1
                    if limit and emitted >= limit:
                        return

    # ----------------------------------------------------------------- writes
    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        conf = config["configurable"]
        thread_id = str(conf["thread_id"])
        ns = conf.get("checkpoint_ns", "")
        type_, blob = self.serde.dumps_typed(checkpoint)
        self.store.set(self._ckpt_col(thread_id, ns), checkpoint["id"], {
            "type": type_,
            "checkpoint": blob,
            "metadata": get_checkpoint_metadata(config, metadata),
            "parent_checkpoint_id": conf.get("checkpoint_id"),
        })
        marker = self.store.get("threads", thread_id) or {"thread_id": thread_id, "namespaces": [], "latest": {}}
        latest = marker.setdefault("latest", {})
        if ns not in marker["namespaces"] or latest.get(ns or "root", "") < checkpoint["id"]:
            if ns not in marker["namespaces"]:
                marker["namespaces"].append(ns)
            latest[ns or "root"] = max(latest.get(ns or "root", ""), checkpoint["id"])
            self.store.set("threads", thread_id, marker)
        return {"configurable": {"thread_id": thread_id, "checkpoint_ns": ns, "checkpoint_id": checkpoint["id"]}}

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        conf = config["configurable"]
        thread_id, ns, cid = str(conf["thread_id"]), conf.get("checkpoint_ns", ""), str(conf["checkpoint_id"])
        col = self._writes_col(thread_id, ns, cid)
        replace = all(w[0] in WRITES_IDX_MAP for w in writes)
        for idx, (channel, value) in enumerate(writes):
            widx = WRITES_IDX_MAP.get(channel, idx)
            doc_id = f"{task_id}~{widx:+06d}"
            if not replace and self.store.get(col, doc_id) is not None:
                continue  # INSERT OR IGNORE semantics
            type_, blob = self.serde.dumps_typed(value)
            self.store.set(col, doc_id, {"task_id": task_id, "task_path": task_path, "idx": widx,
                                         "channel": channel, "type": type_, "value": blob})

    def delete_thread(self, thread_id: str) -> None:
        marker = self.store.get("threads", str(thread_id)) or {"namespaces": [""]}
        for ns in marker["namespaces"]:
            col = self._ckpt_col(str(thread_id), ns)
            for cid, _ in list(self.store.list(col)):
                self.store.delete_collection(self._writes_col(str(thread_id), ns, cid))
                self.store.delete(col, cid)
        self.store.delete("threads", str(thread_id))

    # ------------------------------------------------------- async (wrappers)
    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return self.get_tuple(config)

    async def alist(self, config: RunnableConfig | None, *, filter: dict[str, Any] | None = None,
                    before: RunnableConfig | None = None, limit: int | None = None) -> AsyncIterator[CheckpointTuple]:
        for t in self.list(config, filter=filter, before=before, limit=limit):
            yield t

    async def aput(self, config: RunnableConfig, checkpoint: Checkpoint, metadata: CheckpointMetadata,
                   new_versions: ChannelVersions) -> RunnableConfig:
        return self.put(config, checkpoint, metadata, new_versions)

    async def aput_writes(self, config: RunnableConfig, writes: Sequence[tuple[str, Any]], task_id: str,
                          task_path: str = "") -> None:
        self.put_writes(config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        self.delete_thread(thread_id)

    def get_next_version(self, current: str | None, channel: None) -> str:
        # Adapted from SqliteSaver.get_next_version (URL above) — same monotonically increasing version ids.
        import random

        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(current.split(".")[0])
        return f"{current_v + 1:032}.{random.random():016}"
