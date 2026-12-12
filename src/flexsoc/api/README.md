# Public stage APIs

Each active engineering stage exposes a concrete API accepting its typed Request
and returning its typed Result through `execute(request)`. APIs submit exactly
one Task to the supplied Executor (a LocalExecutor by default). No aggregate
facade or second target catalogue is needed.

```python
from flexsoc.api.design.rtl.graph.api import GraphAPI
from flexsoc.tasks.design.rtl.graph.graph import GraphRequest

result = GraphAPI().execute(GraphRequest("summary", run_dir, "tlul"))
```

Inject an Executor at construction when the caller owns the execution context.
The API does not interpret technical outcomes or run prerequisite stages.
See [execution architecture](../../../docs/development/01_execution.md).
