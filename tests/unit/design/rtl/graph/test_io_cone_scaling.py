"""Reachability must retain each FF event and boundary exactly once."""
from collections import defaultdict
from random import Random

from flexsoc.tasks.design.rtl.graph.io_cones import _reachable


def test_dense_cyclic_cones_match_reference():
    rng = Random(87)
    nodes = tuple(str(i) for i in range(20))
    for _ in range(20):
        links = {node: set(rng.sample(nodes, rng.randrange(12))) for node in nodes}
        endpoints = defaultdict(list)
        for node in rng.sample(nodes, 5):
            endpoints[node] = [("clk", "resolved"), ("", "unresolved")]
        boundaries = set(rng.sample(nodes, 4))
        for start in nodes:
            seen, pending = set(), [start]
            while pending:
                node = pending.pop()
                if node not in seen:
                    seen.add(node)
                    pending.extend(links[node])
            events = [event for node in seen for event in endpoints[node]]
            expected = ({clock for clock, _ in events if clock},
                        bool(events) and all(state == "resolved" for _, state in events),
                        len(events), (seen & boundaries) - {start})
            assert _reachable(start, links, endpoints, boundaries) == expected
