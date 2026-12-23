from .coupling import run

path, gate = run()
print(path, gate["verdict"])
raise SystemExit(int(gate["verdict"] != "PASS"))
