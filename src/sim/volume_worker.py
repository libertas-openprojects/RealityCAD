"""Isolated Netgen/NGSolve process. Netgen and build123d use different OCCT ABIs."""

import json
from pathlib import Path
import numpy as np
from scipy import sparse
from scipy.constants import mu_0, epsilon_0
from netgen.occ import OCCGeometry
import ngsolve as ng


def matrix(space, expression):
    form = ng.BilinearForm(space)
    form += expression
    form.Assemble()
    rows, cols, data = form.mat.COO()
    return sparse.coo_matrix(
        (np.array(data), (np.array(rows), np.array(cols))),
        shape=(space.ndof, space.ndof),
    ).tocsr()


def harmonic(mesh, spec, thermal):
    # e^(i wt), H in A/m, curl in mesh units (inverse mm).
    omega = 2 * np.pi * spec["frequency_Hz"]
    mu = mu_0 * spec["mu_r"]
    sigma = spec["conductivity_S_m"]
    admittance = sigma + 1j * omega * epsilon_0 * spec["epsilon_r"]
    space = ng.HCurl(mesh, complex=True, order=spec["order"], dirichlet=".*")
    h = ng.GridFunction(space)
    h.Set(ng.CF(tuple(spec["surface_H_A_m"])), definedon=mesh.Boundaries(".*"))
    u, v = space.TnT()
    form = ng.BilinearForm(space)
    form += (
        ng.curl(u) * ng.curl(v) + 1j * omega * mu * admittance * 1e-6 * u * v
    ) * ng.dx
    form.Assemble()
    free = space.FreeDofs()
    if not any(free):
        raise ValueError("No free magnetic degrees of freedom. Refine the mesh.")
    rhs = h.vec.CreateVector()
    rhs.data = -form.mat * h.vec
    h.vec.data += form.mat.Inverse(free, inverse="umfpack") * rhs
    error = ng.Projector(free, True)
    residual = ng.Norm(error * (form.mat * h.vec)) / ng.Norm(error * rhs)
    if not np.isfinite(residual) or residual > spec["residual_tolerance"]:
        raise ValueError(f"Unresolved Maxwell residual {residual}")
    e = 1000 * ng.curl(h) / admittance

    def integral(f):
        return (
            np.array(
                ng.Integrate(f, mesh, element_wise=True, order=2 * spec["order"] + 2)
            )
            * 1e-9
        )

    volume = integral(ng.CF(1.0))

    def mean(f):
        return np.column_stack([integral(f[k]) / volume for k in range(3)])

    q = 0.5 * sigma * ng.InnerProduct(e, e).real
    watts = integral(q)
    load = ng.LinearForm(thermal)
    load += 1e-9 * q * thermal.TestFunction() * ng.dx(bonus_intorder=2 * spec["order"])
    load.Assemble()
    return dict(
        load=load.vec.FV().NumPy().copy(),
        H=mean(h),
        E=mean(e),
        volume=volume,
        watts=watts,
        residual=residual,
        dofs=space.ndof,
        mu=mu,
    )


def main():
    spec = json.loads(Path("input.json").read_text())
    geo = OCCGeometry("part.step")
    mesh = ng.Mesh(geo.GenerateMesh(maxh=spec["mesh_mm"]))
    mesh.ngmesh.Save("mesh.vol")
    xyz = np.array([v.point for v in mesh.vertices])
    cells = np.array([[v.nr for v in el.vertices] for el in mesh.Elements()])
    if cells.shape[1] != 4:
        raise ValueError("Expected tetrahedra")
    space = ng.H1(mesh, order=1)
    if space.ndof != len(xyz):
        raise ValueError("Expected one thermal degree of freedom per vertex")
    u, v = space.TnT()
    for name, form in (
        ("mass", 1e-9 * u * v * ng.dx),
        ("conductance", 1e-3 * ng.grad(u) * ng.grad(v) * ng.dx),
        ("surface", 1e-6 * u * v * ng.ds),
    ):
        sparse.save_npz(name + ".npz", matrix(space, form))
    data = harmonic(mesh, spec, space) if "frequency_Hz" in spec else {}
    np.savez("fields.npz", xyz=xyz, cells=cells, **data)


if __name__ == "__main__":
    main()
