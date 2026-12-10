# ovo-telemetry

Standalone distribution of the OVO telemetry SDK. It contains the event
contract client, per-scope consent, SQLite outbox, HTTPS transport and the
stdlib ingestion gateway. The Python package is maintained in `../ovo_telemetry`;
this directory only provides the distribution metadata and the `ovo-telemetry`
console script.

Default behavior is local-only capture. Upload requires an explicit per-scope
grant and an HTTPS endpoint. `DO_NOT_TRACK` always wins.
