"""
LangGraph basics without an LLM: state, nodes, edges, a review loop and a handoff.

The example is a tiny order-approval flow, so the mechanics are visible and
nothing costs money:

  1. State: one shared dict every node reads and updates.
  2. Nodes: plain Python functions that return only the keys they change.
  3. Reducer: the "log" key is appended to instead of overwritten.
  4. Conditional edge: the reviewer decides whether to finish or send the
     work back (a loop with a limit).
  5. Handoff with Command: a node chooses the next node itself.

Run:  uv run learning/learn_langgraph.py
"""

import operator
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command


# 1) STATE: what travels through the graph
class State(TypedDict):
    amount: float                              # order amount in EUR
    approver: str
    attempts: int
    approved: bool
    log: Annotated[list[str], operator.add]    # 3) reducer: lists are added together


# 2) NODES: each returns only what it changes
def intake(state: State) -> dict:
    return {"attempts": 0, "log": [f"intake: objednávka na {state['amount']} €"]}


def router(state: State) -> Command[Literal["approve", "prepare"]]:  # tells the graph the possible targets
    # 5) HANDOFF: the node itself decides who continues (like SM-04 approval limits)
    if state["amount"] <= 500:
        who, goto = "vedúci oddelenia", "approve"
    else:
        who, goto = "nákupný manažér", "prepare"
    return Command(update={"approver": who, "log": [f"router: schvaľuje {who} -> {goto}"]}, goto=goto)


def prepare(state: State) -> dict:
    attempts = state["attempts"] + 1
    return {"attempts": attempts, "log": [f"prepare: podklady, pokus {attempts}"]}


def review(state: State) -> dict:
    ok = state["attempts"] >= 2                # pretend the first version is always incomplete
    return {"approved": ok, "log": [f"review: {'v poriadku' if ok else 'chýbajú ponuky, späť'}"]}


def approve(state: State) -> dict:
    return {"approved": True, "log": [f"approve: schválil {state['approver']}"]}


# 4) CONDITIONAL EDGE: a function that returns the name of the next node
def after_review(state: State) -> str:
    if state["approved"]:
        return "approve"
    if state["attempts"] >= 3:                 # loop limit, otherwise it could run forever
        return END
    return "prepare"


graph = StateGraph(State)
for name, fn in [("intake", intake), ("router", router), ("prepare", prepare),
                 ("review", review), ("approve", approve)]:
    graph.add_node(name, fn)
graph.add_edge(START, "intake")
graph.add_edge("intake", "router")             # router chooses its next step via Command
graph.add_edge("prepare", "review")
graph.add_conditional_edges("review", after_review, ["approve", "prepare", END])
graph.add_edge("approve", END)
app = graph.compile()

if __name__ == "__main__":
    for amount in (300, 3000):
        result = app.invoke({"amount": amount, "approver": "", "attempts": 0, "approved": False, "log": []})
        print(f"\n=== Objednávka {amount} € -> schválené: {result['approved']}")
        for line in result["log"]:
            print("  ", line)

    print("\n=== Graf (Mermaid, dá sa vložiť do README):")
    print(app.get_graph().draw_mermaid())
