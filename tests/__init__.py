import os

# These suites check call-by-call behaviour against a fake Brain; the cache and
# prefetch (common/brain_cache.py) are covered by tests/test_brain_cache.py.
os.environ["BRAIN_PREFETCH"] = "0"
# Los pedidos que crean los tests no van al registro del dashboard.
os.environ["DASHBOARD_DB"] = ":memory:"
os.environ["PROGRAMADOS_DB"] = ":memory:"
# Ni Claude directo ni la réplica local de Brain en los tests (aunque exista .env.local).
os.environ["LLM_PROVIDER"] = ""
os.environ["BRAIN_FUENTE"] = ""
