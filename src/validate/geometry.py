"""OCP solid checks. Count seam occurrences, ignoring collapsed pole edges."""

from collections import Counter
from OCP.BRep import BRep_Tool
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BOPAlgo import BOPAlgo_CheckerSI
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS


def check_solid(part):
    solids = part.solids()
    if len(solids) != 1 or not BRepCheck_Analyzer(part.wrapped).IsValid():
        raise ValueError("invalid or multiple solids")
    for shell in solids[0].shells():
        counts = Counter()
        edges = TopExp_Explorer(shell.wrapped, TopAbs_EDGE)
        while edges.More():
            edge = TopoDS.Edge(edges.Current())
            if not BRep_Tool.Degenerated_s(edge):
                counts[hash(edge)] += 1
            edges.Next()
        if not BRep_Tool.IsClosed_s(shell.wrapped) or any(
            n != 2 for n in counts.values()
        ):
            raise ValueError("open or nonmanifold shell")
    checker = BOPAlgo_CheckerSI()
    checker.AddArgument(part.wrapped)
    checker.Perform()
    if checker.HasErrors() or checker.DS().Interferences().Extent():
        raise ValueError("solid self-interference")
