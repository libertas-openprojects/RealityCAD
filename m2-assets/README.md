# M2 pinned toolchain assets (`m2-assets/`)

Self-contained, hash-pinned solver toolchain for the RealityCAD **M2 structural
adapter** (CalculiX) and mesh generation (gmsh). Everything here is **reference /
reproducibility** material for the build — the working Python runtime lives in the
repo `.venv` (gmsh) and `ccx/run-ccx` (CalculiX).

Design rule (Q2, ratified 2026-12-22): **staged pinned artifacts** — rebuild ccx on
Debian bookworm, pin the gmsh wheel + runtime debs, version-stamp in run manifests.
No conda / nix / containers at run time.

Verify integrity of everything below from this directory:

```sh
cd m2-assets && sha256sum -c SHA256SUMS
```

---

## 1. Inventory

| Path | What | Size |
|---|---|---|
| `ccx/bin/CalculiX` | CalculiX 2.24 solver, rebuilt on bookworm | 7.4 M |
| `ccx/lib/*.so*` | ccx runtime closure (8 libs, glibc excluded) | 46 M |
| `ccx/run-ccx` | wrapper: sets `LD_LIBRARY_PATH=ccx/lib`, execs the solver | — |
| `ccx_2.24.src.tar.bz2` | CalculiX 2.24 **source** tarball (reproducible input) | 1.5 M |
| `ccxsrc/` | extracted build tree (recipe reproducibility; `build/` inside) | — |
| `wheels/gmsh-4.15.2-*.whl` | gmsh 4.15.2 manylinux wheel | 39 M |
| `debs/*.deb` | 26 bookworm amd64 debs = full gmsh runtime closure | 3.4 M |
| `stage-ccx-libs.sh` | recursive `ldd` closure stager (writes `ccx/lib`) | — |
| `install-native-libs.sh` | offline gmsh native-lib reconstructor (reads `debs/`) | — |
| `_smoke/smoke_static.inp` | minimal linear-static smoke deck (regression) | — |
| `reference/` | HomeFab FEM reference: `fem.py`, `load_cases.py`, `params.py`, `test_fem.py`, `design-verification-procedure.md` | — |
| `SHA256SUMS` | 37 hash-pinned artifacts | — |
| `build6.log`, `build7.log` | ccx build logs (`build7` = successful) | — |

Key hashes (full list in `SHA256SUMS`):

```
313194ffe7e2e883ca8efb32a934f41fb747ab206c05f248afa65f34c111ed0e  ccx/bin/CalculiX
99fb4f9b0ec19b100a914c3a097ea1e7f0c22f715b96338acc4a66b63306a2e2  ccx_2.24.src.tar.bz2
4076a948ce22625330d1413d4982e22b5c69fc2f0f7951f5df64c778cf54108c  wheels/gmsh-4.15.2-py2.py3-none-manylinux_2_24_x86_64.whl
```

---

## 2. Version stamps

| Component | Version | Source |
|---|---|---|
| CalculiX | 2.24 | `ccx_2.24.src.tar.bz2` |
| gmsh | 4.15.2 | PyPI manylinux wheel |
| Base OS | Debian 12 bookworm, glibc **2.36-9+deb12u15** | rebuild target |
| gcc / gfortran | 12.2.0-14+deb12u1 | bookworm |
| cmake (build) | 4.5.1 (pip) | apt cmake 3.25 < ccx's 3.28 req |
| OpenBLAS | 0.3.21+ds-4 | bookworm |
| ARPACK | 3.8.0-3 | bookworm |
| SPOOLES | 2.2-14 (**static** `libspooles.a`, linked in) | bookworm |
| ccx binary GLIBC need | max **GLIBC_2.35** (runs on bookworm 2.36) | verified |

The staged `ccx/lib` closure (8 libs): `libopenblas.so.0`, `liblapack.so.3`,
`libgfortran.so.5`, `libblas.so.3`, `libarpack.so.2`, `libgomp.so.1`,
`libquadmath.so.0`, `libgcc_s.so.1`. **glibc-family libs (`libc`, `libm`, `libmvec`)
are deliberately NOT staged** — they stay with the system dynamic loader; a bookworm
glibc 2.36 host/container is a hard requirement.

---

## 3. CalculiX build recipe (verified 2026-12-22)

Run in a **Debian bookworm** container (glibc 2.36). Each `--rm` container starts
clean, so install everything in one shot.

```sh
apt-get update && apt-get install -y build-essential gfortran \
    libopenblas-dev libarpack2-dev libspooles-dev
python3 -m pip install cmake          # apt cmake 3.25 < ccx 2.24's required 3.28

tar -xjf ccx_2.24.src.tar.bz2         # extracts ./CalculiX/ccx_2.24/src/ FLAT
cd CalculiX/ccx_2.24/src
mkdir src && mv *.c *.f *.h src/      # CMake globs src/*.c src/*.f; headers sit with sources
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DSPOOLES=ON \
  -DSPOOLES_LIBRARY_DIR=/usr/lib/x86_64-linux-gnu/libspooles.a \
  -DARPACK_ROOT=/usr \
  -DBLAS_openblas_LIBRARY=/usr/lib/x86_64-linux-gnu/libopenblas.so
cmake --build build -j"$(nproc)"      # binary lands at build/CalculiX
```

Copy `build/CalculiX` over `ccx/bin/CalculiX` (the shipped binary is this build).

---

## 4. ccx runtime staging

`stage-ccx-libs.sh` walks the recursive `ldd` closure of `ccx/bin/CalculiX` and copies
every non-glibc dependency into `ccx/lib` under its requested soname. Run in a
bookworm container with the runtime libs present:

```sh
apt-get update && apt-get install -y libopenblas0 libarpack2 libgfortran5 libgomp1
bash m2-assets/stage-ccx-libs.sh
```

The script excludes glibc-family sonames with `grep -E` (see gotcha #7).

---

## 5. gmsh runtime

The wheel alone is not enough on a slim image — gmsh needs the X11 / OpenGL /
fontconfig closure. The complete closure is the **26 debs** in `debs/` (9 X11/OpenGL
base + 17 fontconfig/freetype/X11-ext), hash-pinned in `SHA256SUMS`.

```sh
# 1. install the wheel into the venv
.venv/bin/python -m pip install --no-index m2-assets/wheels/gmsh-4.15.2-py2.py3-none-manylinux_2_24_x86_64.whl

# 2. reconstruct the native-lib closure (offline, hash-verified)
bash m2-assets/install-native-libs.sh            # -> .venv/native

# 3. run gmsh with the native libs on the loader path
export LD_LIBRARY_PATH="$PWD/.venv/native/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
.venv/bin/python -c "import gmsh; gmsh.initialize(); gmsh.finalize()"
```

`install-native-libs.sh` verifies `SHA256SUMS` first (fails closed on any mismatch),
then `dpkg-deb -x` every deb into the target (default `.venv/native`).

Relation to `scripts/bookworm-amd64.sha256` + `scripts/cad_runtime.py`: that is the
M0/M1 gmsh-runtime fetch mechanism (9 debs, `pool/main` paths, fetched from
deb.debian.org). `m2-assets/debs` (26 debs) is the M2 superset local cache — it
includes those same 9 (re-fetched from the identical verified pool paths) plus the 17
additional debs. `install-native-libs.sh` rebuilds the full closure offline.

---

## 6. Usage

**CalculiX** — run from the job directory; the wrapper points the loader at `ccx/lib`:

```sh
m2-assets/ccx/run-ccx -i jobname        # reads jobname.inp, writes jobname.{frd,dat,cvg,sta,msg}
```

**gmsh** — as in §5 step 3 (Python API or the `gmsh` CLI in `.venv/bin`).

---

## 7. Verification evidence (2026-12-22)

- **ccx smoke** — `_smoke/smoke_static.inp` (unit cube, single C3D8, x=0 face fully
  fixed, distributed transverse tip load) run via `run-ccx` in a **fresh bookworm
  container with none of the runtime libs installed** (only `ccx/lib` on
  `LD_LIBRARY_PATH`): `ldd` resolves entirely from `ccx/lib`; solver reports
  **"Job finished"**, exit 0, using the **SPOOLES** symmetric sparse solver; writes
  `.frd`/`.cvg`/`.sta`. Confirms the staged binary + libs are self-contained apart
  from system glibc.
- **gmsh closure** — the 26-deb set extracted to a scratch native dir gives
  `ldd libgmsh.so.4.15` **zero unresolved deps**, and `gmsh.initialize()/finalize()`
  succeeds (4.15.2). `install-native-libs.sh` reproduces this end-to-end.

---

## 8. Gotchas (all hit during staging)

1. **Tarball name trap.** `ccx_2.24.tar.bz2` (2.5 M) is a **prebuilt binary**
   (GLIBC-2.38 host build) despite its name; `ccx_2.24.src.tar.bz2` (1.5 M) is the
   **source**. Always use the `.src` tarball.
2. **Flat source layout.** The source tarball extracts flat; CMake expects a `src/`
   subdirectory and the `.h` headers must sit alongside the sources in it.
3. **glibc mismatch.** A host-built ccx (Fedora, glibc 2.43) needs GLIBC_2.38, above
   bookworm's 2.36 — hence the bookworm rebuild. The shipped binary needs ≤ GLIBC_2.35.
4. **cmake too old in apt.** bookworm's cmake 3.25 < ccx 2.24's 3.28 requirement; use
   pip cmake (4.5.1).
5. **Clean containers.** Every `--rm` container needs a full `apt-get update` + install;
   never assume prior container state.
6. **SELinux.** The `:Z` label is required on every `-v` mount or executables hit
   "Permission denied".
7. **glibc exclusion.** `stage-ccx-libs.sh` filters glibc sonames with `grep -E`; an
   earlier bash `case`-glob version silently failed and staged `libc`/`libm`/`libmvec`.
8. **SPOOLES is static.** Linked from `libspooles.a` into the binary, so it is *not* a
   runtime dep — that's why it is absent from `ccx/lib`.