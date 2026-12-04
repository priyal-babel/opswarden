"""The durable checkpointer must let a *new* process resume a paused graph."""
import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from opswarden.storage.checkpointer import DocStoreSaver
from opswarden.storage.docstore import SQLiteDocStore


class S(TypedDict):
    log: Annotated[list, operator.add]


def _build(saver):
    g = StateGraph(S)
    g.add_node("a", lambda s: {"log": ["a"]})
    g.add_node("b", lambda s: {"log": [f"b:{interrupt('approve?')}"]})
    g.add_node("c", lambda s: {"log": ["c"]})
    g.add_edge(START, "a"); g.add_edge("a", "b"); g.add_edge("b", "c"); g.add_edge("c", END)
    return g.compile(checkpointer=saver)


def test_resume_after_restart(tmp_path):
    db = str(tmp_path / "ck.db")
    cfg = {"configurable": {"thread_id": "t1"}}
    g1 = _build(DocStoreSaver(SQLiteDocStore(db)))
    g1.invoke({"log": []}, cfg)
    del g1
    g2 = _build(DocStoreSaver(SQLiteDocStore(db)))        # new process, same durable file
    assert g2.get_state(cfg).next == ("b",)
    assert g2.invoke(Command(resume="yes"), cfg)["log"] == ["a", "b:yes", "c"]
    assert len(list(g2.get_state_history(cfg))) >= 4
    saver = DocStoreSaver(SQLiteDocStore(db))
    saver.delete_thread("t1")
    assert saver.get_tuple(cfg) is None
