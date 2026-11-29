"""Studio JSON-RPC backend server package.

The server is the single business backend for the Tauri desktop shell. It
speaks newline-delimited JSON-RPC 2.0 over stdio and reuses ``studio.core``,
``studio.pipeline`` and ``studio.deps`` without changing their internals.
"""
