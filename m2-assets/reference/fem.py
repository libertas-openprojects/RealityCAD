"""gmsh -> CalculiX linear-buckling pipeline for OpenFab parts.

Deck contract, derived from the CalculiX 2.24 sources. These are the
non-obvious rules this module encodes:

* ``*BUCKLE`` parameters go on ONE comma-separated line ``nev,tol,ncv,mxiter``.
  ``splitline.f`` stops at the first space character, so that line must contain
  no spaces at all. ``tol <= 0`` defaults to 1e-2, ``ncv <= 0`` to ``5*nev``,
  ``mxiter <= 0`` to 1000.
* ``buckles.f`` zeroes ``nforc``/``nload``/``nbody``, so **loads must be declared
  after the ``*BUCKLE`` line** or they are silently discarded.
* ``arpackbu.c`` solves the reference state internally, so no preceding static
  step is required and the in-step load *is* the reference load. Eigenvalues are
  pure load multipliers on that reference.
* C3D10 face labels (``e_c3d.f`` ``ifacet`` table; the digit of ``Sx`` is used
  directly as the face index): S1=face{1,2,3} (opposite node 4), S2={1,2,4}
  (opp 3), S3={2,3,4} (opp 1), S4={1,3,4} (opp 2).
* ``*SURFACE`` must precede all ``*STEP``; per-element ``el, Sx`` data lines are
  supported by ``surfaces.f``.
* Eigenvalues are written to the ``.dat`` file by ``writebv.f`` as ``(i7,2x,e14.7)``.

gmsh 4.15.2 quirks handled here:
* ``getElements`` returns a list holding one ndarray per element type.
* Element tags are non-contiguous, so everything is renumbered to 1..N.
* ``Mesh.ElementOrder=2`` must be set *before* ``generate(3)``; the equivalent
  ``setOrder`` call is a silent no-op.
* 2nd-order tet midnodes are ordered (1,2),(2,3),(3,1),(1,4),(3,4),(2,4) -- the
  last two swapped versus Abaqus C3D10. The permutation is detected
  topologically from the 2nd-order surface triangles (exact on curved
  geometry, where midnodes sit on the true edge and off the chord midpoint
  by the sagitta), applied, and guarded by an element-size-scaled
  chord-midpoint sanity check.
"""

from __future__ import annotations

import re
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

__all__ = [
    "C3D10_FACES",
    "TetMesh",
    "BucklingResult",
    "mesh_part",
    "boundary_faces",
    "boundary_face_geometry",
    "write_buckle_deck",
    "run_ccx",
    "parse_buckling_factors",
    "relative_refinement_change",
    "buckling_check",
]

# C3D10 faces as (corner indices into the 4 corner nodes, S label). Corner
# indices are 0-based into the tet's corner nodes in Abaqus C3D10 order.
C3D10_FACES = (
    ((1, 2, 3), "S3"),  # opposite corner 1
    ((0, 2, 3), "S4"),  # opposite corner 2
    ((0, 1, 3), "S2"),  # opposite corner 3
    ((0, 1, 2), "S1"),  # opposite corner 4
)

# Abaqus C3D10 midside convention: (corner a, corner b, midnode slot), 0-based.
ABA_MID_EDGES = ((0, 1, 4), (1, 2, 5), (2, 0, 6), (0, 3, 7), (1, 3, 8), (2, 3, 9))


@dataclass(frozen=True)
class TetMesh:
    """A C3D10 mesh with 1-based contiguous node and element labels."""

    coords: np.ndarray  # (nnode, 3) float; row i is node label i + 1
    conn: np.ndarray  # (nel, 10) int; Abaqus-ordered 1-based node labels
    midside_perm: tuple  # detected (gmsh slot -> abaqus slot) permutation

    @property
    def n_nodes(self) -> int:
        return len(self.coords)

    @property
    def n_elements(self) -> int:
        return len(self.conn)


@dataclass(frozen=True)
class BucklingResult:
    """Outcome of one ``*BUCKLE`` run."""

    factors: list[float]  # ascending eigenvalues (load multipliers)
    n_nodes: int
    n_elements: int
    midside_perm: tuple
    stdout_tail: str


def _flat(x) -> np.ndarray:
    """Flatten gmsh's list-of-one-ndarray-per-element-type returns."""
    if isinstance(x, (list, tuple)):
        parts = [np.asarray(p).ravel() for p in x]
        return np.concatenate(parts) if parts else np.array([], dtype=np.int64)
    return np.asarray(x).ravel()


def _detect_midside_perm_topo(
    vconn: np.ndarray, tri_rows: np.ndarray
) -> dict[int, int] | None:
    """Detect the gmsh->Abaqus midside permutation from surface-triangle topology.

    gmsh writes 2nd-order surface triangles (MSH type 9) with nodes ordered
    corner, corner, corner, mid(0,1), mid(1,2), mid(2,0); on a flat box the
    midnodes sit at chord midpoints to 3.6e-15 mm, confirming the convention.
    Every boundary face of a volume tet then identifies which gmsh midside
    slot carries the midnode of which corner pair, so voting across all
    boundary faces yields the permutation with no geometric tolerance --
    essential because on curved surfaces the midnodes sit on the true edge,
    off the chord midpoint by the sagitta (up to ~0.5 mm at CL=6 on the
    load-lock chamber), which breaks chord matching.

    Returns ``{gmsh_slot: ABA_MID_EDGES index}``, or None if ambiguous,
    tied, or not a permutation (fail closed rather than guess).
    """
    face_map: dict[frozenset, dict[frozenset, int]] = {}
    for row in tri_rows:
        a, b, c, m12, m23, m31 = (int(row[k]) for k in range(6))
        face_map[frozenset((a, b, c))] = {
            frozenset((a, b)): m12,
            frozenset((b, c)): m23,
            frozenset((c, a)): m31,
        }

    votes: list[dict[int, int]] = [{} for _ in range(6)]
    for row in vconn:
        corners = [int(row[k]) for k in range(4)]
        for f in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3)):
            fm = face_map.get(frozenset(corners[i] for i in f))
            if fm is None:
                continue  # interior face
            for edge_fs, mtag in fm.items():
                slot = next((s for s in range(4, 10) if int(row[s]) == mtag), None)
                if slot is None:
                    return None  # boundary-edge midnode absent from the tet
                for i, (ca, cb, _) in enumerate(ABA_MID_EDGES):
                    if frozenset((corners[ca], corners[cb])) == edge_fs:
                        votes[slot - 4][i] = votes[slot - 4].get(i, 0) + 1
                        break

    perm: dict[int, int] = {}
    for slot in range(6):
        if not votes[slot]:
            return None
        ranked = sorted(votes[slot].items(), key=lambda kv: (-kv[1], kv[0]))
        if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
            return None  # tie -> ambiguous
        perm[slot] = ranked[0][0]
    if len(set(perm.values())) != 6:
        return None
    return perm


def mesh_part(
    part,
    char_length: float,
    *,
    min_fraction: float = 6.0,
    curvature_elements: float = 0.0,
    name: str = "part",
) -> TetMesh:
    """Mesh a build123d ``Part`` or a STEP file path into a C3D10 tet mesh.

    ``char_length`` is the target element size in the model's units (mm for the
    STEP files this project exports). ``curvature_elements`` > 0 additionally
    caps the element size near curved boundaries (gmsh
    ``Mesh.MeshSizeFromCurvature``). It is required for geometries with
    small-radius walls: at a coarse ``char_length`` the second-order map
    folds on hole bores (sagitta approaches the hole radius) and ccx e_c3d
    rejects the deck with "nonpositive jacobian determinant" (exit 201).
    Measured on the fused RIE boundary at CL=8: off -> 30 folded elements
    (worst det -125 mm^3); 8 -> 0 folded (+0.11); 12 -> 0 folded (+1.08,
    47.7k tets / 82.8k nodes). Global refinement does NOT fix it (CL=6
    still folds 25) because the folding is curvature-driven, and
    ``Mesh.HighOrderOptimize`` must not be used as a workaround: it removes
    the folding by dragging midside nodes off the curved edges, breaking the
    equidistance invariant validated below (residual 0.38 mm > tolerance).
    """
    import gmsh

    tmp = None
    if isinstance(part, (str, Path)):
        step_path = Path(part)
    else:
        from build123d import export_step

        tmp = tempfile.TemporaryDirectory()
        step_path = Path(tmp.name) / f"{name}.step"
        export_step(part, str(step_path))

    try:
        already = gmsh.isInitialized()
        if not already:
            gmsh.initialize()
        try:
            gmsh.model.add(name)
            gmsh.merge(str(step_path))
            gmsh.model.occ.synchronize()
            gmsh.option.setNumber("Mesh.ElementOrder", 2)
            gmsh.option.setNumber("Mesh.CharacteristicLengthMax", float(char_length))
            gmsh.option.setNumber(
                "Mesh.CharacteristicLengthMin", float(char_length) / min_fraction
            )
            if curvature_elements > 0:
                gmsh.option.setNumber(
                    "Mesh.MeshSizeFromCurvature", float(curvature_elements)
                )
            gmsh.model.mesh.generate(3)

            nres = gmsh.model.mesh.getNodes()
            otags = np.asarray(nres[0], dtype=np.int64)
            oxyz = np.asarray(nres[1], dtype=np.float64).reshape(-1, 3)
            if len(otags) != len(oxyz):
                raise RuntimeError(
                    f"node tag/coord mismatch: {len(otags)} vs {len(oxyz)}"
                )

            etypes, etags, econn = gmsh.model.mesh.getElements(3)
            types = [int(t) for t in np.asarray(etypes).ravel()]
            if types != [11]:
                raise RuntimeError(f"expected only C3D10 (MSH type 11), got {types}")
            oetags = _flat(etags)
            flat = _flat(econn)
            nn = len(flat) // max(1, len(oetags))
            if nn != 10:
                raise RuntimeError(f"expected 10 nodes per tet, got {nn}")
            econn = flat.reshape(-1, nn)

            # 2nd-order surface triangles carry the midside convention.
            stypes, stags, sconn = gmsh.model.mesh.getElements(2)
            tri_blocks = []
            for i, t in enumerate(np.asarray(stypes).ravel()):
                if int(t) != 9:
                    continue
                blk = np.asarray(sconn[i]).ravel()
                n_s = len(np.asarray(stags[i]).ravel())
                if n_s == 0 or len(blk) % n_s:
                    raise RuntimeError("malformed surface element block")
                tri_blocks.append(blk.reshape(-1, len(blk) // n_s))
            if not tri_blocks:
                raise RuntimeError("no 2nd-order surface triangles (MSH type 9) found")
            tri_rows = np.concatenate(tri_blocks)

            pos = {int(t): i for i, t in enumerate(otags)}
            perm = _detect_midside_perm_topo(econn, tri_rows)
            if perm is None:
                raise RuntimeError(
                    "gmsh midside permutation is ambiguous or non-uniform; cannot map to C3D10"
                )
            idx = list(range(10))
            for gmsh_slot, abq_slot in perm.items():
                idx[4 + abq_slot] = 4 + gmsh_slot
            aba = econn.copy()
            aba[:, 4:] = aba[:, 4:][:, [j - 4 for j in idx[4:]]]

            # fail closed: after remap every midnode must be the true midpoint
            # of its edge. For a straight edge that is the chord midpoint, but
            # on a curved edge (e.g. one spanning a small-radius hole) gmsh
            # correctly places the midnode ON the curved edge, off the chord
            # midpoint by the sagitta -- which reaches the hole radius and so
            # exceeds any fixed chord tolerance. The geometry-independent
            # invariant is equidistance: the midnode of edge (a,b) lies on the
            # perpendicular bisector of a-b, hence |M-a| == |M-b|. A wrong
            # permutation seats the midnode on a different edge and breaks
            # equidistance by ~element size. Measured on the fused RIE boundary:
            # correct remap max residual 9e-4 mm; the naive identity perm gives
            # up to 11.2 mm with 33k of 126k midedges over 1 mm. A per-edge
            # tolerance of 5% of edge length (floor 0.02 mm) separates them by
            # ~300x either way.
            def xyz(label: int) -> np.ndarray:
                return oxyz[pos[int(label)]]

            for row in aba:
                for a, b, m_ in ABA_MID_EDGES:
                    A = xyz(row[a])
                    B = xyz(row[b])
                    M = xyz(row[m_])
                    tol_eq = max(0.02, 0.05 * np.linalg.norm(B - A))
                    resid = abs(np.linalg.norm(M - A) - np.linalg.norm(M - B))
                    if resid > tol_eq:
                        raise RuntimeError(
                            f"C3D10 midside assignment violated after remap: "
                            f"midnode of edge ({a},{b}) not equidistant from its "
                            f"corners (residual {resid:.4f} mm > {tol_eq:.4f} mm)"
                        )

            tag2new = {int(t): i + 1 for i, t in enumerate(otags)}
            conn = np.array(
                [[tag2new[int(t)] for t in row] for row in aba], dtype=np.int64
            )
            return TetMesh(
                coords=oxyz, conn=conn, midside_perm=tuple(sorted(perm.items()))
            )
        finally:
            if not already:
                gmsh.finalize()
    finally:
        if tmp is not None:
            tmp.cleanup()


def boundary_faces(conn: np.ndarray) -> dict[tuple[int, int, int], tuple[int, str]]:
    """Boundary faces of a C3D10 mesh.

    Returns ``{sorted corner triple: (element index, S label)}``. A face lies on
    the boundary iff it belongs to exactly one element.
    """
    counts: dict[tuple[int, int, int], int] = {}
    for row in conn:
        c = row[:4]
        for idxs, _s in C3D10_FACES:
            key = tuple(sorted(int(c[i]) for i in idxs))
            counts[key] = counts.get(key, 0) + 1

    faces: dict[tuple[int, int, int], tuple[int, str]] = {}
    for e_i, row in enumerate(conn):
        c = row[:4]
        for idxs, s in C3D10_FACES:
            key = tuple(sorted(int(c[i]) for i in idxs))
            if counts[key] == 1:
                faces[key] = (e_i, s)
    return faces


def boundary_face_geometry(faces, conn: np.ndarray, coords: np.ndarray):
    """Yield ``(corner_triple, element_index, S_label, centroid, outward_normal)``.

    The normal comes from the flat corner triangle, oriented away from the tet's
    opposite corner so it points out of the solid.
    """
    for key, (e_i, s_label) in faces.items():
        corners = conn[e_i][:4]
        opp = None
        for idxs, _s in C3D10_FACES:
            if tuple(sorted(int(corners[j]) for j in idxs)) == key:
                opp = next(j for j in range(4) if j not in idxs)
                break
        if opp is None:  # pragma: no cover - defensive
            continue

        v = coords[[int(corners[j]) - 1 for j in range(4) if j != opp]]
        v0, v1, v2 = v
        n = np.cross(v1 - v0, v2 - v0)
        norm = float(np.linalg.norm(n))
        if norm == 0.0:
            continue
        n = n / norm
        if float(np.dot(n, coords[int(corners[opp]) - 1] - v0)) > 0.0:
            n = -n
        yield key, e_i, s_label, v.mean(axis=0), n


def write_buckle_deck(
    mesh: TetMesh,
    *,
    e_mpa: float,
    nu: float,
    surfaces: dict[str, list[tuple[int, str]]],
    fixed_nodes: list[int],
    loads: list[tuple[str, str, float]],
    nev: int = 6,
    tol: float = 1e-2,
    ncv: int | None = None,
    mxiter: int = 1000,
    heading: str = "",
) -> str:
    """Write an Abaqus ``*BUCKLE`` deck per the contract in the module docstring.

    ``surfaces`` maps a surface name to ``[(element label, S label), ...]``.
    ``loads`` is ``[(surface name, load type, magnitude), ...]``; type ``P`` is
    pressure in model units per unit area.
    """
    if ncv is None:
        ncv = 5 * nev
    lines = ["*Heading"]
    if heading:
        lines.append(f"** {heading}")

    lines.append("*Node")
    for i, (x, y, z) in enumerate(mesh.coords, 1):
        lines.append(f"{i}, {x:.6f}, {y:.6f}, {z:.6f}")

    lines.append("*Element, type=C3D10, ELSET=EALL")
    for i, row in enumerate(mesh.conn, 1):
        lines.append(f"{i}, " + ",".join(str(int(v)) for v in row))
    lines.append("*Elset, elset=EALL, generate")
    lines.append(f"1, {mesh.n_elements}")

    if fixed_nodes:
        lines.append("*Nset, nset=FIXED")
        for i in range(0, len(fixed_nodes), 10):
            lines.append(",".join(str(int(v)) for v in fixed_nodes[i : i + 10]))

    lines.append("*Material, name=steel")
    lines.append("*Elastic")
    lines.append(f"{e_mpa}, {nu}")
    lines.append("*Solid Section, elset=EALL, material=steel")

    if fixed_nodes:
        lines.append("*Boundary")
        lines.append("FIXED, 1, 3")

    # *SURFACE must precede every *STEP
    for name, entries in surfaces.items():
        lines.append(f"*Surface, name={name}, type=element")
        for el, s in entries:
            lines.append(f"{int(el)}, {s}")

    lines.append("*Step")
    lines.append("*Buckle")
    # one comma-separated line, no spaces (splitline.f stops at the first space)
    lines.append(f"{nev},{tol:g},{ncv},{mxiter}")
    # loads AFTER *Buckle: buckles.f zeroes nforc/nload/nbody
    if loads:
        lines.append("*Dload")
        for name, ltype, mag in loads:
            lines.append(f"{name}, {ltype}, {mag}")
    lines.append("*End Step")
    return "\n".join(lines) + "\n"


def run_ccx(
    deck_text: str, workdir: Path, job: str, ccx: Path, *, timeout: int = 3600
) -> subprocess.CompletedProcess:
    """Write ``job.inp`` into ``workdir`` and run the ccx wrapper there."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / f"{job}.inp").write_text(deck_text)
    return subprocess.run(
        [str(ccx), "-i", job],
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def parse_buckling_factors(dat_path: Path) -> list[float]:
    """Read the eigenvalues ``writebv.f`` put in the ``.dat`` file."""
    text = Path(dat_path).read_text()
    idx = text.find("B U C K L I N G")
    if idx < 0:
        raise RuntimeError(f"no buckling section in {dat_path}")
    section = text[idx:]
    factors = [
        float(m.group(2))
        for m in re.finditer(r"^\s*(\d+)\s+([-+]?\d\.\d+E[+-]\d+)\s*$", section, re.M)
    ]
    if not factors:
        raise RuntimeError(f"no eigenvalues parsed from {dat_path}")
    return factors


def relative_refinement_change(values: Sequence[float]) -> float:
    """Relative change between the two finest levels of a refinement history.

    ``values`` lists the decision quantity (e.g. buckling λ₁) per mesh
    refinement level, coarse to fine — the order ``buckling_check`` results
    accumulate in when character length decreases. Returns
    ``|v[n-1] - v[n]| / |v[n]|``, the quantity the design verification
    procedure's convergence gate compares against ``CONVERGENCE_THRESHOLD``.
    """
    if len(values) < 2:
        raise ValueError("convergence needs at least two refinement levels")
    coarse, fine = values[-2], values[-1]
    if fine == 0:
        raise ValueError("finest-level quantity is zero; cannot form a relative change")
    return abs(coarse - fine) / abs(fine)


def buckling_check(
    part,
    *,
    char_length: float,
    curvature_elements: float = 0.0,
    e_mpa: float,
    nu: float,
    workdir: Path,
    ccx: Path,
    select_loaded,
    select_fixed,
    pressure_mpa: float,
    nev: int = 6,
    tol: float = 1e-2,
    mxiter: int = 1000,
    job: str = "buckle",
    heading: str = "",
    timeout: int = 3600,
) -> BucklingResult:
    """Mesh ``part``, solve ``*BUCKLE`` under a reference pressure, return factors.

    ``select_loaded`` receives ``(corner_triple, element_index, S_label,
    centroid, outward_normal)`` and returns True for faces carrying the pressure.
    ``select_fixed`` receives the ``(nnode, 3)`` coordinate array and returns the
    1-based node labels to fully constrain.

    The reference pressure is ``pressure_mpa``, so eigenvalue *k* is the factor
    by which that pressure must be scaled to reach mode *k*'s critical load.
    """
    mesh = mesh_part(part, char_length, curvature_elements=curvature_elements, name=job)
    faces = boundary_faces(mesh.conn)

    loaded: list[tuple[int, str]] = []
    geometry = boundary_face_geometry(faces, mesh.conn, mesh.coords)
    for key, e_i, s_label, centroid, normal in geometry:
        if select_loaded(key, e_i, s_label, centroid, normal):
            loaded.append((e_i + 1, s_label))
    if not loaded:
        raise RuntimeError("select_loaded matched no boundary faces")

    fixed = select_fixed(mesh.coords)
    if not fixed:
        raise RuntimeError("select_fixed matched no nodes")

    deck = write_buckle_deck(
        mesh,
        e_mpa=e_mpa,
        nu=nu,
        surfaces={"PRESSURE": loaded},
        fixed_nodes=list(fixed),
        loads=[("PRESSURE", "P", pressure_mpa)],
        nev=nev,
        tol=tol,
        mxiter=mxiter,
        heading=heading,
    )
    result = run_ccx(deck, Path(workdir), job, ccx, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(
            f"ccx failed (exit {result.returncode}):\n"
            f"{result.stdout[-2000:]}\n{result.stderr[-1000:]}"
        )
    factors = parse_buckling_factors(Path(workdir) / f"{job}.dat")
    return BucklingResult(
        factors=factors,
        n_nodes=mesh.n_nodes,
        n_elements=mesh.n_elements,
        midside_perm=mesh.midside_perm,
        stdout_tail=result.stdout[-2000:],
    )
