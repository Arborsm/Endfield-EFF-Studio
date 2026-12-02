/**
 * JSON-RPC client over the Tauri sidecar bridge.
 *
 * The frontend never touches backend stdio: requests go through the Rust
 * `studio_invoke` command; responses and notifications come back as
 * `studio-rpc` Tauri events, correlated by `id`.
 */
import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';
import {
  NATIVE_PICKERS,
  pickDirectory,
  pickFile,
  pickSaveFile,
  type PickerOptions,
} from '../native/pickers';
import type { RpcMethodMap, RpcMethodName, RpcOptionalParamsMethod } from './schema';

export interface JsonRpcErrorObject {
  code: number;
  message: string;
  data?: unknown;
}

export class RpcError extends Error {
  readonly code: number;
  readonly data?: unknown;

  constructor(error: JsonRpcErrorObject) {
    super(error.message);
    this.code = error.code;
    this.data = error.data;
  }
}

interface PendingEntry {
  resolve: (value: unknown) => void;
  reject: (error: unknown) => void;
}

interface RpcMessage {
  jsonrpc?: string;
  id?: number | string | null;
  method?: string;
  params?: unknown;
  result?: unknown;
  error?: JsonRpcErrorObject;
}

type NotificationHandler = (params: unknown) => void;

const pending = new Map<number | string, PendingEntry>();
const notificationHandlers = new Map<string, Set<NotificationHandler>>();
const anyNotificationHandlers = new Set<(method: string, params: unknown) => void>();
let nextId = 1;
let initialized: Promise<void> | null = null;

export function initRpc(): Promise<void> {
  if (!initialized) {
    initialized = (async () => {
      if (typeof window === 'undefined' || !('__TAURI_INTERNALS__' in window)) {
        return;
      }
      await listen<RpcMessage>('studio-rpc', (event) => {
        handleMessage(event.payload);
      });
      await listen('studio-backend-exit', () => {
        const err = new Error('backend process exited unexpectedly');
        for (const [id, entry] of pending.entries()) {
          pending.delete(id);
          entry.reject(err);
        }
      });
    })();
  }
  return initialized;
}

function handleMessage(message: RpcMessage): void {
  if (!message || typeof message !== 'object') {
    return;
  }
  if (
    message.id != null &&
    (Object.hasOwn(message, 'result') || Object.hasOwn(message, 'error'))
  ) {
    const entry = pending.get(message.id);
    if (entry) {
      pending.delete(message.id);
      if (message.error) {
        entry.reject(new RpcError(message.error));
      } else {
        entry.resolve(message.result);
      }
    }
    return;
  }
  if (typeof message.method === 'string') {
    const handlers = notificationHandlers.get(message.method);
    if (handlers) {
      for (const handler of handlers) {
        handler(message.params);
      }
    }
    for (const handler of anyNotificationHandlers) {
      handler(message.method, message.params);
    }
  }
}

/**
 * `app.pick*` is a shell concern, not a backend one: on Linux/macOS the Tauri
 * dialog plugin answers it directly (see `native/pickers.ts`), everywhere else
 * the request goes to the Python backend exactly as before.
 */
const HOST_PICKERS: Record<string, (options: PickerOptions) => Promise<unknown>> = {
  'app.pickDirectory': pickDirectory,
  'app.pickFile': pickFile,
  'app.pickSaveFile': pickSaveFile,
};

/** Call a strongly-typed JSON-RPC method whose params are optional. */
export async function call<M extends RpcOptionalParamsMethod>(
  method: M,
  params?: RpcMethodMap[M]['params'],
): Promise<RpcMethodMap[M]['result']>;

/** Call a strongly-typed JSON-RPC method with required params. */
export async function call<M extends RpcMethodName>(
  method: M,
  params: RpcMethodMap[M]['params'],
): Promise<RpcMethodMap[M]['result']>;

/** Generic fallback overload for untyped or viewer-private JSON-RPC methods. */
export async function call<T = unknown>(method: string, params?: unknown): Promise<T>;

export async function call<T = unknown>(method: string, params?: unknown): Promise<T> {
  if (typeof window === 'undefined' || !('__TAURI_INTERNALS__' in window)) {
    throw new Error('backend unavailable outside Tauri host');
  }
  const hostPicker = HOST_PICKERS[method];
  if (NATIVE_PICKERS && hostPicker) {
    const pickerParams =
      params && typeof params === 'object' ? (params as PickerOptions) : {};
    return (await hostPicker(pickerParams)) as T;
  }
  await initRpc();
  const id = nextId++;
  const promise = new Promise<T>((resolve, reject) => {
    pending.set(id, {
      resolve: resolve as (value: unknown) => void,
      reject,
    });
  });
  try {
    await invoke('studio_invoke', {
      message: { jsonrpc: '2.0', id, method, params: params ?? {} },
    });
  } catch (error) {
    pending.delete(id);
    throw error;
  }
  return promise;
}

/** Subscribe to a server notification method. Returns an unsubscribe fn. */
export function onNotification(method: string, handler: NotificationHandler): () => void {
  let set = notificationHandlers.get(method);
  if (!set) {
    set = new Set();
    notificationHandlers.set(method, set);
  }
  set.add(handler);
  return () => {
    set.delete(handler);
  };
}

/** Subscribe to every notification (used by logging/debug surfaces). */
export function onAnyNotification(
  handler: (method: string, params: unknown) => void,
): () => void {
  anyNotificationHandlers.add(handler);
  return () => {
    anyNotificationHandlers.delete(handler);
  };
}
